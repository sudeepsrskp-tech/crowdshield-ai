"""Security regression suite covering Flask & FastAPI auth audit findings."""

from datetime import datetime, timedelta
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from alembic import command
from alembic.config import Config as AlembicConfig
from fastapi.testclient import TestClient
from werkzeug.security import generate_password_hash

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import keystroke as ks
from app import create_app
from config import Config
from fastapi_app.core.security import hash_password
from fastapi_app.db import User, create_engine_for_url, create_session_factory, get_db
from fastapi_app.main import create_fastapi_app
from routes import auth as flask_auth_routes


def _solve_pow(sample: dict, email: str, difficulty: int = 4) -> int:
    payload = ks.payload_for_pow(sample, email)
    nonce = 0
    while True:
        ok, _ = ks.verify_pow(payload, nonce, difficulty=difficulty)
        if ok:
            return nonce
        nonce += 1


class AuthAuditRegressionTests(unittest.TestCase):
    def setUp(self):
        flask_auth_routes._LOGIN_LIMITER.reset()
        flask_auth_routes._REGISTER_LIMITER.reset()
        flask_auth_routes._PASSWORD_CHANGE_LIMITER.reset()
        self.app = create_app()
        self.app.config["TESTING"] = True
        self.client = self.app.test_client()

    def tearDown(self):
        flask_auth_routes._LOGIN_LIMITER.reset()
        flask_auth_routes._REGISTER_LIMITER.reset()
        flask_auth_routes._PASSWORD_CHANGE_LIMITER.reset()

    def test_flask_register_validates_email_username_and_duplicate_conflict(self):
        sample = ks.empty_features()
        # 1) Reject malformed email
        bad_email = self.client.post(
            "/api/auth/register",
            json={
                "username": "alice_dev",
                "email": "not-an-email",
                "password": "Password123!",
                "keystroke": {"features": sample},
                "pow_nonce": 0,
            },
        )
        self.assertEqual(bad_email.status_code, 400)

        # 2) Reject <3 char username
        short_user = self.client.post(
            "/api/auth/register",
            json={
                "username": "al",
                "email": "al@example.com",
                "password": "Password123!",
                "keystroke": {"features": sample},
                "pow_nonce": 0,
            },
        )
        self.assertEqual(short_user.status_code, 400)

        # 3) DB duplicate race on INSERT cleanly maps to 409 Conflict instead of 500
        nonce = _solve_pow(sample, "alice@example.com", Config.POW_DIFFICULTY)
        with patch(
            "routes.auth.query_db",
            side_effect=[None, Exception("Duplicate entry 'alice' for key 'username' (1062)")],
        ):
            race_res = self.client.post(
                "/api/auth/register",
                json={
                    "username": "alice_dev",
                    "email": "alice@example.com",
                    "password": "Password123!",
                    "keystroke": {"features": sample},
                    "pow_nonce": nonce,
                },
            )
        self.assertEqual(race_res.status_code, 409)

    def test_flask_login_prevents_session_fixation_and_guards_csrf_origin_and_cookies(self):
        # Verify production cookie flag when FLASK_DEBUG=False
        with patch.object(Config, "DEBUG", False):
            prod_app = create_app()
            self.assertTrue(prod_app.config["SESSION_COOKIE_HTTPONLY"])
            self.assertEqual(prod_app.config["SESSION_COOKIE_SAMESITE"], "Lax")
            self.assertTrue(prod_app.config["SESSION_COOKIE_SECURE"])

        # Pre-seed a fixation marker inside session before login
        with self.client.session_transaction() as sess:
            sess["fixation_trap"] = "pre_auth_value"

        user_row = {
            "id": 11,
            "username": "alice",
            "email": "alice@example.com",
            "password_hash": generate_password_hash("Secret123!"),
            "is_admin": 0,
            "profile_complete": 1,
            "token_version": 2,
            "failed_login_attempts": 0,
        }
        sample = ks.empty_features()
        nonce = _solve_pow(sample, "alice@example.com", Config.POW_DIFFICULTY)
        with patch("routes.auth.query_db", side_effect=[user_row, None, None, None]):
            res = self.client.post(
                "/api/auth/login",
                json={
                    "email": "alice@example.com",
                    "password": "Secret123!",
                    "keystroke": {"features": sample},
                    "pow_nonce": nonce,
                },
            )
        self.assertEqual(res.status_code, 200)
        with self.client.session_transaction() as sess:
            self.assertNotIn("fixation_trap", sess)
            self.assertEqual(sess.get("token_version"), 2)

        # Untrusted Origin on mutation is rejected with 403 CSRF guard
        csrf_res = self.client.put(
            "/api/auth/profile",
            headers={"Origin": "https://evil-attacker.example"},
            json={"full_name": "Evil"},
        )
        self.assertEqual(csrf_res.status_code, 403)

    def test_flask_live_session_validation_blocks_revoked_demoted_and_locked_cookies(self):
        self.app.config["ENFORCE_LIVE_SESSION_CHECK"] = True

        # 1) Old token_version rejected cleanly after password rotation
        with self.client.session_transaction() as sess:
            sess["user_id"] = 2
            sess["is_admin"] = False
            sess["token_version"] = 1

        with patch("utils.decorators.query_db", side_effect=[{"id": 2, "is_admin": 0, "token_version": 2}]):
            revoked = self.client.get("/api/campaigns/mine")
        self.assertEqual(revoked.status_code, 401)

        # 2) Admin cookie demoted in DB immediately receives 403 on admin endpoint
        with self.client.session_transaction() as sess:
            sess["user_id"] = 2
            sess["is_admin"] = True
            sess["token_version"] = 2

        with patch("utils.decorators.query_db", side_effect=[{"id": 2, "is_admin": 0, "token_version": 2}, None]):
            demoted = self.client.get("/api/admin/users")
        self.assertEqual(demoted.status_code, 403)

        # 3) Active 6-hour login_block revokes /api/auth/me even with valid cookie
        with self.client.session_transaction() as sess:
            sess["user_id"] = 2
            sess["is_admin"] = False
            sess["token_version"] = 2

        future_block = {"id": 9, "blocked_until": datetime.now() + timedelta(hours=3), "unblocked_early": False}
        with patch("utils.decorators.query_db", side_effect=[{"id": 2, "is_admin": 0, "token_version": 2}, future_block]):
            me_res = self.client.get("/api/auth/me")
        self.assertEqual(me_res.status_code, 200)
        self.assertIsNone(me_res.get_json()["user"])

    def test_flask_password_reuse_rejected_and_rate_limits_enforced(self):
        self.app.config["ENFORCE_SECURITY_GUARDS"] = True
        with self.client.session_transaction() as sess:
            sess["user_id"] = 2
            sess["is_admin"] = False

        user_row = {"id": 2, "password_hash": generate_password_hash("SamePass123!"), "token_version": 1}
        with patch("routes.auth.query_db", return_value=user_row):
            reuse_res = self.client.put(
                "/api/auth/password",
                json={"current_password": "SamePass123!", "new_password": "SamePass123!"},
            )
        self.assertEqual(reuse_res.status_code, 400)
        self.assertIn("different", reuse_res.get_json()["error"].lower())

        # Repeated wrong current_password attempts trigger 429 throttle
        for _ in range(5):
            with patch("routes.auth.query_db", return_value=user_row):
                r = self.client.put(
                    "/api/auth/password",
                    json={"current_password": "WrongPassword!", "new_password": "BrandNew99!"},
                )
            self.assertEqual(r.status_code, 400)
        with patch("routes.auth.query_db", return_value=user_row):
            throttled = self.client.put(
                "/api/auth/password",
                json={"current_password": "WrongPassword!", "new_password": "BrandNew99!"},
            )
        self.assertEqual(throttled.status_code, 429)

    def test_fastapi_v2_password_reuse_and_wrong_password_throttle(self):
        with tempfile.TemporaryDirectory() as tmpdir, patch.dict(
            os.environ,
            {
                "JWT_SECRET_KEY": "synthetic-audit-v2-jwt-secret-32bytes!",
                "SECRET_KEY": "synthetic-audit-v2-app-secret-32bytes!",
            },
            clear=False,
        ):
            db_url = f"sqlite:///{(Path(tmpdir) / 'audit_v2.db').as_posix()}"
            alembic_cfg = AlembicConfig(os.path.join(BACKEND_DIR, "alembic.ini"))
            alembic_cfg.set_main_option("sqlalchemy.url", db_url)
            command.upgrade(alembic_cfg, "head")

            engine = create_engine_for_url(db_url)
            try:
                SessionLocal = create_session_factory(db_url)
                SessionLocal.configure(bind=engine)
                with SessionLocal() as db:
                    db.add(
                        User(
                            username="v2_user",
                            email="v2user@example.com",
                            password_hash=hash_password("CurrentV2@123"),
                            is_admin=False,
                            profile_complete=True,
                            token_version=1,
                        )
                    )
                    db.commit()

                v2_app = create_fastapi_app()

                def _override_db():
                    db = SessionLocal()
                    try:
                        yield db
                    finally:
                        db.close()

                v2_app.dependency_overrides[get_db] = _override_db
                with TestClient(v2_app) as v2_client:
                    sample = ks.empty_features()
                    nonce = _solve_pow(sample, "v2user@example.com", Config.POW_DIFFICULTY)
                    login_res = v2_client.post(
                        "/api/v2/auth/login",
                        json={
                            "email": "v2user@example.com",
                            "password": "CurrentV2@123",
                            "keystroke": {"features": sample},
                            "pow_nonce": nonce,
                        },
                    )
                    self.assertEqual(login_res.status_code, 200)
                    token = login_res.json()["access_token"]

                    reuse_res = v2_client.put(
                        "/api/v2/auth/password",
                        headers={"Authorization": f"Bearer {token}"},
                        json={"current_password": "CurrentV2@123", "new_password": "CurrentV2@123"},
                    )
                    self.assertEqual(reuse_res.status_code, 400)
                    self.assertIn("different", reuse_res.json()["error"].lower())

                    for _ in range(5):
                        bad = v2_client.put(
                            "/api/v2/auth/password",
                            headers={"Authorization": f"Bearer {token}"},
                            json={"current_password": "WrongV2@999", "new_password": "BetterV2@999"},
                        )
                        self.assertEqual(bad.status_code, 400)
                    throttled = v2_client.put(
                        "/api/v2/auth/password",
                        headers={"Authorization": f"Bearer {token}"},
                        json={"current_password": "WrongV2@999", "new_password": "BetterV2@999"},
                    )
                    self.assertEqual(throttled.status_code, 429)
            finally:
                engine.dispose()
