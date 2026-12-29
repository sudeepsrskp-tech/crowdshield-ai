"""Phase 16 static validation tests for Dockerfiles, .dockerignore, nginx & Compose."""

from pathlib import Path
import unittest

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]


class DockerComposePhase16Tests(unittest.TestCase):
    def test_docker_compose_valid_yaml_and_multi_service_wiring(self):
        compose_path = REPO_ROOT / "docker-compose.yml"
        self.assertTrue(compose_path.is_file())
        data = yaml.safe_load(compose_path.read_text(encoding="utf-8"))

        services = data.get("services") or {}
        expected_services = {"postgres", "redis", "migrate", "fastapi", "celery_worker", "mysql", "flask", "frontend"}
        self.assertEqual(set(services.keys()), expected_services)

        # pgvector image & healthchecks
        self.assertIn("pgvector/pgvector", services["postgres"]["image"])
        self.assertIn("healthcheck", services["postgres"])
        self.assertIn("healthcheck", services["redis"])
        self.assertIn("healthcheck", services["mysql"])
        self.assertIn("healthcheck", services["fastapi"])

        # Migration runs before fastapi & celery_worker
        self.assertEqual(services["migrate"]["command"], ["alembic", "upgrade", "head"])
        self.assertEqual(services["fastapi"]["depends_on"]["migrate"]["condition"], "service_completed_successfully")
        self.assertEqual(services["celery_worker"]["depends_on"]["migrate"]["condition"], "service_completed_successfully")

        # Exact module entrypoints match repository layout
        self.assertIn("fastapi_app.main:app", " ".join(services["fastapi"]["command"]))
        self.assertIn("fastapi_app.workers.celery_app:celery_app", " ".join(services["celery_worker"]["command"]))
        flask_cmd = " ".join(services["flask"]["command"])
        self.assertIn("app:app", flask_cmd)
        self.assertIn("0.0.0.0", flask_cmd)

        # FastAPI and Celery share private_uploads_data volume cleanly
        self.assertIn("private_uploads_data:/var/lib/crowdshield/private_uploads", services["fastapi"]["volumes"])
        self.assertIn("private_uploads_data:/var/lib/crowdshield/private_uploads", services["celery_worker"]["volumes"])
        self.assertNotIn("private_uploads_data:/var/lib/crowdshield/private_uploads", services["frontend"].get("volumes", []))

        # Legacy MySQL schema mounted read-only
        self.assertIn("./backend/schema.sql:/docker-entrypoint-initdb.d/01-schema.sql:ro", services["mysql"]["volumes"])

    def test_dockerfiles_and_ignore_files_enforce_non_root_and_secret_hygiene(self):
        backend_df = (REPO_ROOT / "backend" / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn("USER appuser", backend_df)
        self.assertIn("tesseract-ocr", backend_df)
        self.assertIn("uvicorn", backend_df)

        backend_ignore = (REPO_ROOT / "backend" / ".dockerignore").read_text(encoding="utf-8")
        for pat in (".env", "myenv/", "private_uploads/", "__pycache__/"):
            self.assertIn(pat, backend_ignore)

        frontend_df = (REPO_ROOT / "frontend" / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn("AS builder", frontend_df)
        self.assertIn("FROM nginx:", frontend_df)
        self.assertIn("npm run typecheck && npm run build", frontend_df)

        frontend_ignore = (REPO_ROOT / "frontend" / ".dockerignore").read_text(encoding="utf-8")
        self.assertIn("node_modules/", frontend_ignore)
        self.assertIn(".env", frontend_ignore)

        nginx_conf = (REPO_ROOT / "frontend" / "nginx.conf").read_text(encoding="utf-8")
        self.assertIn("try_files $uri $uri/ /index.html;", nginx_conf)
        self.assertIn("X-Content-Type-Options", nginx_conf)
        self.assertIn("X-Frame-Options", nginx_conf)

    def test_docker_env_example_contains_placeholders_only(self):
        env_example = (REPO_ROOT / ".env.docker.example").read_text(encoding="utf-8")
        self.assertIn("CHANGE_ME_STRONG_POSTGRES_PASSWORD", env_example)
        self.assertIn("CHANGE_ME_JWT_SECRET_AT_LEAST_32_CHARS", env_example)
        self.assertNotIn("sk-", env_example)
        self.assertNotIn("AIza", env_example)
        self.assertNotIn("rzp_live_", env_example)


if __name__ == "__main__":
    unittest.main()
