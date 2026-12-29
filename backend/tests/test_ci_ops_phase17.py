"""Phase 17 tests: deep readiness probes, JSON log formatting & GitHub Actions CI validation."""

import io
import json
import logging
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from alembic import command
from alembic.config import Config as AlembicConfig
from fastapi.testclient import TestClient
import yaml

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO_ROOT = Path(BACKEND_DIR).parent
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from config import Config
from fastapi_app.core.logging_config import JsonLogFormatter
from fastapi_app.db import User, create_engine_for_url, create_session_factory, get_db
from fastapi_app.db.seed_demo import seed_demo_data
from fastapi_app.main import create_fastapi_app


class CIOpsPhase17Tests(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "phase17_ops.db"
        self.db_url = f"sqlite:///{self.db_path.as_posix()}"
        self.upload_dir = Path(self._tmpdir.name) / "private_uploads"

        self._orig_upload_dir = Config.PRIVATE_UPLOAD_DIR
        self._orig_db_url = Config.DATABASE_URL
        Config.PRIVATE_UPLOAD_DIR = str(self.upload_dir)

        alembic_cfg = AlembicConfig(os.path.join(BACKEND_DIR, "alembic.ini"))
        alembic_cfg.set_main_option("sqlalchemy.url", self.db_url)
        command.upgrade(alembic_cfg, "head")

        self.engine = create_engine_for_url(self.db_url)
        self.SessionLocal = create_session_factory(self.db_url)
        self.SessionLocal.configure(bind=self.engine)

        self.app = create_fastapi_app()

    def tearDown(self):
        Config.PRIVATE_UPLOAD_DIR = self._orig_upload_dir
        Config.DATABASE_URL = self._orig_db_url
        self.app.dependency_overrides.clear()
        self.engine.dispose()
        self._tmpdir.cleanup()

    def test_readiness_endpoint_reports_ready_with_healthy_db_and_503_when_unconfigured(self):
        def _ok_db():
            db = self.SessionLocal()
            try:
                yield db
            finally:
                db.close()

        self.app.dependency_overrides[get_db] = _ok_db
        client = TestClient(self.app)
        ready = client.get("/api/v2/health/ready")
        self.assertEqual(ready.status_code, 200)
        body = ready.json()
        self.assertEqual(body["status"], "ready")
        self.assertEqual(body["checks"]["database"]["status"], "ok")
        self.assertEqual(body["checks"]["ml_detector"]["status"], "ok")
        self.assertEqual(body["checks"]["private_storage"]["status"], "ok")
        self.assertNotIn("sqlite", json.dumps(body))

        # Remove DB override and unset DATABASE_URL -> must return 503 cleanly without leaking connection info
        self.app.dependency_overrides.clear()
        Config.DATABASE_URL = ""
        with patch.dict(os.environ, {"DATABASE_URL": ""}, clear=False):
            unready = client.get("/api/v2/health/ready")
        self.assertEqual(unready.status_code, 503)
        self.assertEqual(unready.json()["status"], "not_ready")
        self.assertEqual(unready.json()["checks"]["database"]["status"], "unconfigured")

    def test_json_log_formatter_emits_valid_json_lines(self):
        formatter = JsonLogFormatter()
        stream = io.StringIO()
        handler = logging.StreamHandler(stream)
        handler.setFormatter(formatter)

        test_logger = logging.getLogger("crowdshield.test.json")
        test_logger.handlers = [handler]
        test_logger.setLevel(logging.INFO)
        test_logger.propagate = False
        test_logger.info("request_id=abc123 method=GET path=/api/v2/health/ready status=200")

        parsed = json.loads(stream.getvalue().strip())
        self.assertEqual(parsed["level"], "INFO")
        self.assertEqual(parsed["logger"], "crowdshield.test.json")
        self.assertIn("request_id=abc123", parsed["message"])
        self.assertIn("timestamp", parsed)

    def test_github_actions_ci_workflow_covers_all_required_gates(self):
        ci_path = REPO_ROOT / ".github" / "workflows" / "ci.yml"
        self.assertTrue(ci_path.is_file())
        raw = ci_path.read_text(encoding="utf-8")
        wf = yaml.safe_load(raw)

        # Note: PyYAML parses YAML `on:` key cleanly (or True in YAML 1.1)
        triggers = wf.get("on") or wf.get(True)
        self.assertIsNotNone(triggers)
        self.assertIn("pull_request", triggers)

        jobs = wf.get("jobs") or {}
        self.assertEqual(set(jobs.keys()), {"backend-ci", "frontend-ci", "docker-build-smoke"})
        self.assertEqual(jobs["docker-build-smoke"]["needs"], ["backend-ci", "frontend-ci"])

        # Assert required CI checks exist in workflow text
        for expected_cmd in (
            "pip install -r backend/requirements.txt",
            "python -m compileall",
            "unittest discover -s backend/tests -v",
            "alembic -c backend/alembic.ini upgrade head --sql",
            "npm ci",
            "npm run typecheck",
            "npm test",
            "npm run build",
            "docker compose -f docker-compose.yml --env-file .env.docker.example config -q",
        ):
            self.assertIn(expected_cmd, raw)

    def test_synthetic_demo_seeder_is_idempotent_and_rejects_missing_password(self):
        with self.SessionLocal() as db:
            with self.assertRaises(ValueError):
                seed_demo_data(db, admin_email="admin@example.com", admin_password="")
            first = seed_demo_data(db, admin_email="admin@crowdfundpro.com", admin_password="SyntheticLocalPassword!1")
            second = seed_demo_data(db, admin_email="admin@crowdfundpro.com", admin_password="SyntheticLocalPassword!1")
            self.assertEqual(first, second)
            self.assertEqual(db.query(User).filter(User.email == "admin@crowdfundpro.com").count(), 1)


if __name__ == "__main__":
    unittest.main()
