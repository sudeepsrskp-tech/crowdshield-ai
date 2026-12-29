"""Phase 15 cross-stack security hardening, RBAC abuse matrix, CORS & secret-leak tests."""

from decimal import Decimal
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

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from config import Config
from fastapi_app.core.dependencies import CurrentActor, create_actor_token
from fastapi_app.core.errors import ForbiddenError
from fastapi_app.core.security import hash_password
from fastapi_app.db import Campaign, User, create_engine_for_url, create_session_factory, get_db
from fastapi_app.documents.storage import PrivateStorage
from fastapi_app.main import create_fastapi_app


class _LogListHandler(logging.Handler):
    def __init__(self):
        super().__init__()
        self.messages: list[str] = []

    def emit(self, record):
        self.messages.append(self.format(record))


class SecurityHardeningPhase15Tests(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "phase15_sec.db"
        self.db_url = f"sqlite:///{self.db_path.as_posix()}"
        self.upload_dir = Path(self._tmpdir.name) / "private_uploads"

        self._env_patch = patch.dict(
            os.environ,
            {
                "JWT_SECRET_KEY": "synthetic-phase15-jwt-super-secret-key!",
                "SECRET_KEY": "synthetic-phase15-app-super-secret-key!",
                "DATABASE_URL": self.db_url,
            },
            clear=False,
        )
        self._env_patch.start()

        self._orig_upload_dir = Config.PRIVATE_UPLOAD_DIR
        self._orig_max_bytes = Config.MAX_UPLOAD_BYTES
        Config.PRIVATE_UPLOAD_DIR = str(self.upload_dir)

        alembic_cfg = AlembicConfig(os.path.join(BACKEND_DIR, "alembic.ini"))
        alembic_cfg.set_main_option("sqlalchemy.url", self.db_url)
        command.upgrade(alembic_cfg, "head")

        self.engine = create_engine_for_url(self.db_url)
        self.SessionLocal = create_session_factory(self.db_url)
        self.SessionLocal.configure(bind=self.engine)

        self.app = create_fastapi_app()

        def _override_get_db():
            db = self.SessionLocal()
            try:
                yield db
            except Exception:
                db.rollback()
                raise
            finally:
                db.close()

        self.app.dependency_overrides[get_db] = _override_get_db
        self.client = TestClient(self.app)

        with self.SessionLocal() as db:
            admin = User(
                username="admin_p15",
                email="admin_p15@example.com",
                password_hash=hash_password("AdminSec@123"),
                is_admin=True,
                profile_complete=True,
                token_version=1,
            )
            donor = User(
                username="donor_p15",
                email="donor_p15@example.com",
                password_hash=hash_password("DonorSec@123"),
                is_admin=False,
                profile_complete=True,
                token_version=1,
            )
            db.add_all([admin, donor])
            db.flush()

            camp = Campaign(
                title="Security Audit Campaign",
                description="Hardening verification test campaign.",
                goal_amount=Decimal("25000.00"),
                current_amount=Decimal("0.00"),
                currency="INR",
                creator_id=donor.id,
                status="pending",
                is_active=True,
            )
            db.add(camp)
            db.commit()

            self.admin_id = admin.id
            self.donor_id = donor.id
            self.camp_id = camp.id

        self.admin_headers = {
            "Authorization": f"Bearer {create_actor_token(CurrentActor(user_id=self.admin_id, username='admin_p15', is_admin=True, profile_complete=True))}"
        }
        self.donor_headers = {
            "Authorization": f"Bearer {create_actor_token(CurrentActor(user_id=self.donor_id, username='donor_p15', is_admin=False, profile_complete=True))}"
        }

    def tearDown(self):
        Config.PRIVATE_UPLOAD_DIR = self._orig_upload_dir
        Config.MAX_UPLOAD_BYTES = self._orig_max_bytes
        self.app.dependency_overrides.clear()
        self.engine.dispose()
        self._tmpdir.cleanup()
        self._env_patch.stop()

    def test_security_headers_and_nostore_cache_on_sensitive_routes(self):
        health = self.client.get("/api/v2/health")
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(health.headers.get("X-Frame-Options"), "DENY")
        self.assertEqual(health.headers.get("Referrer-Policy"), "no-referrer")
        self.assertIn("geolocation=()", health.headers.get("Permissions-Policy", ""))

        auth_cfg = self.client.get("/api/v2/auth/config")
        self.assertEqual(auth_cfg.status_code, 200)
        self.assertEqual(auth_cfg.headers.get("Cache-Control"), "no-store")

        admin_llm = self.client.get("/api/v2/admin/llm/status", headers=self.admin_headers)
        self.assertEqual(admin_llm.status_code, 200)
        self.assertEqual(admin_llm.headers.get("Cache-Control"), "no-store")

    def test_no_secrets_or_passwords_leaked_in_public_endpoints_or_request_logs(self):
        logger = logging.getLogger("crowdshield.fastapi")
        capture = _LogListHandler()
        logger.addHandler(capture)
        try:
            # 1) Public metadata endpoints never reveal secret keys
            for path in ("/api/v2/health", "/api/v2/auth/config", "/api/v2/payments/config", "/api/v2/blockchain/status"):
                res = self.client.get(path)
                self.assertEqual(res.status_code, 200)
                dumped = json.dumps(res.json())
                self.assertNotIn("synthetic-phase15", dumped)
                self.assertNotIn("WALLET_PRIVATE_KEY", dumped)

            # 2) Sensitive credentials/passwords/tokens submitted in failing requests never hit logs
            self.client.get("/api/v2/auth/me", headers={"Authorization": "Bearer secret-forged-token-999"})
            self.client.post(
                "/api/v2/auth/login",
                json={"email": "donor_p15@example.com", "password": "UltraSecretUserPassword!99", "pow_nonce": 0},
            )
            self.client.post(
                "/api/v2/payments/create-order",
                json={"campaign_id": self.camp_id, "amount": 500, "payment_method": "card", "card_number": "4111222233334444"},
                headers=self.donor_headers,
            )

            all_logs = "\n".join(capture.messages)
            self.assertNotIn("secret-forged-token-999", all_logs)
            self.assertNotIn("UltraSecretUserPassword!99", all_logs)
            self.assertNotIn("4111222233334444", all_logs)
        finally:
            logger.removeHandler(capture)

    def test_bounded_upload_read_and_path_traversal_protection(self):
        Config.MAX_UPLOAD_BYTES = 1024
        oversized = self.client.post(
            f"/api/v2/campaigns/{self.camp_id}/documents",
            files={"file": ("huge.pdf", io.BytesIO(b"%PDF-1.4\n" + b"A" * 2048), "application/pdf")},
            headers=self.donor_headers,
        )
        self.assertEqual(oversized.status_code, 413)
        self.assertEqual(oversized.json()["code"], "file_too_large")

        storage = PrivateStorage(self.upload_dir)
        for bad_path in ("../.env", "campaigns/../../backend/config.py", "..\\..\\secret.txt", ""):
            with self.assertRaises(ForbiddenError):
                storage.resolve_safe_path(bad_path)

    def test_rbac_abuse_matrix_denies_anonymous_and_non_admin_across_all_v2_admin_endpoints(self):
        admin_routes = [
            ("POST", f"/api/v2/admin/campaigns/{self.camp_id}/approve", {}),
            ("POST", f"/api/v2/admin/campaigns/{self.camp_id}/reject", {"reason": "test"}),
            ("GET", "/api/v2/admin/ml/status", None),
            ("POST", "/api/v2/admin/ml/score", {"amount_inr": 500}),
            ("GET", f"/api/v2/admin/campaigns/{self.camp_id}/graph-risk", None),
            ("POST", "/api/v2/admin/risk-events/1/review", {"decision": "cleared"}),
            ("POST", "/api/v2/admin/documents/1/process", {}),
            ("POST", "/api/v2/admin/document-findings/1/review", {"decision": "confirmed_match"}),
            ("GET", "/api/v2/admin/llm/status", None),
            ("POST", "/api/v2/admin/llm/briefing", {"campaign_id": self.camp_id}),
            ("POST", "/api/v2/admin/llm/embed-preview", {"text": "test"}),
            ("POST", "/api/v2/admin/rag/index", {"campaign_id": self.camp_id}),
            ("POST", "/api/v2/admin/rag/search", {"campaign_id": self.camp_id, "query": "quote"}),
            ("POST", "/api/v2/admin/rag/query", {"campaign_id": self.camp_id, "question": "quote"}),
            ("GET", "/api/v2/admin/rag/eval", None),
            ("POST", "/api/v2/admin/investigations/run", {"campaign_id": self.camp_id}),
            ("GET", "/api/v2/admin/investigations", None),
            ("POST", "/api/v2/admin/investigations/1/decision", {"decision": "approved"}),
            ("GET", "/api/v2/admin/blockchain/records", None),
            ("POST", "/api/v2/admin/blockchain/records", {"campaign_id": self.camp_id, "tx_hash": "0x" + "1" * 64}),
            ("POST", "/api/v2/admin/blockchain/verify", {"tx_hash": "0x" + "1" * 64}),
        ]

        for method, path, body in admin_routes:
            anon_res = self.client.request(method, path, json=body)
            self.assertEqual(anon_res.status_code, 401, f"Expected 401 for anon {method} {path}, got {anon_res.status_code}")

            donor_res = self.client.request(method, path, json=body, headers=self.donor_headers)
            self.assertEqual(donor_res.status_code, 403, f"Expected 403 for donor {method} {path}, got {donor_res.status_code}")

    def test_cors_preflight_allows_configured_origin_and_blocks_untrusted_origin(self):
        good = self.client.options(
            "/api/v2/health",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "GET",
            },
        )
        self.assertEqual(good.headers.get("access-control-allow-origin"), "http://localhost:5173")

        evil = self.client.options(
            "/api/v2/health",
            headers={
                "Origin": "https://evil.example",
                "Access-Control-Request-Method": "GET",
            },
        )
        self.assertIsNone(evil.headers.get("access-control-allow-origin"))


if __name__ == "__main__":
    unittest.main()
