"""Phase 6 tests: JWT auth, password hashing, PoW + keystroke biometrics, 6h lockouts & RBAC."""

from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from alembic import command
from alembic.config import Config as AlembicConfig
from fastapi.testclient import TestClient
import jwt

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import keystroke as ks
from config import Config
from fastapi_app.core.security import hash_password
from fastapi_app.db import (
    AuditLog,
    KeystrokeLog,
    KeystrokeProfile,
    LoginBlock,
    Notification,
    User,
    create_engine_for_url,
    create_session_factory,
    get_db,
)
from fastapi_app.main import create_fastapi_app


def _solve_pow(sample: dict, email: str, difficulty: int = 4) -> int:
    payload = ks.payload_for_pow(sample, email)
    nonce = 0
    while True:
        ok, _ = ks.verify_pow(payload, nonce, difficulty=difficulty)
        if ok:
            return nonce
        nonce += 1


def _key_events(count: int = 8, dwell: float = 95.0, flight: float = 115.0, backspaces: int = 0) -> list[dict]:
    events = []
    t = 0.0
    for i in range(count):
        key = f"Key{chr(65 + (i % 26))}"
        events.append({"key": key, "type": "down", "t": t})
        events.append({"key": key, "type": "up", "t": t + dwell})
        t += dwell
        if backspaces > 0 and i == 3:
            for _ in range(backspaces):
                t += 120.0
                events.append({"key": "Backspace", "type": "down", "t": t})
                events.append({"key": "Backspace", "type": "up", "t": t + 70.0})
                t += 70.0
        if i < count - 1:
            t += flight
    return events


class AuthPhase6Tests(unittest.TestCase):
    def setUp(self):
        self._env_patch = patch.dict(
            os.environ,
            {
                "JWT_SECRET_KEY": "synthetic-phase6-jwt-test-secret-32bytes!",
                "KEYSTROKE_ENCRYPTION_KEY": "",
                "SECRET_KEY": "synthetic-phase6-app-secret-key-32bytes!!",
            },
            clear=False,
        )
        self._env_patch.start()

        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "phase6_auth.db"
        self.db_url = f"sqlite:///{self.db_path.as_posix()}"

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

    def tearDown(self):
        self.app.dependency_overrides.clear()
        self.engine.dispose()
        self._tmpdir.cleanup()
        self._env_patch.stop()

    def _register_user(self, username="synth_priya", email="priya@example.com", password="Password@123", events=None):
        events = events if events is not None else _key_events()
        sample = ks.extract_features(events)
        nonce = _solve_pow(sample, email, difficulty=int(Config.POW_DIFFICULTY))
        return self.client.post(
            "/api/v2/auth/register",
            json={
                "username": username,
                "email": email,
                "password": password,
                "pow_nonce": nonce,
                "keystroke": {"events": events},
            },
        )

    def _login_user(self, email, password, events=None, use_fallback=False, fallback_token=None):
        events = events if events is not None else _key_events()
        sample = ks.extract_features(events)
        nonce = _solve_pow(sample, email, difficulty=int(Config.POW_DIFFICULTY))
        return self.client.post(
            "/api/v2/auth/login",
            json={
                "email": email,
                "password": password,
                "pow_nonce": nonce,
                "keystroke": {"events": events},
                "use_fallback": use_fallback,
                "fallback_token": fallback_token,
            },
        )

    def test_auth_config_works_without_db_and_exposes_no_secrets(self):
        with patch.dict(os.environ, {"DATABASE_URL": ""}, clear=False), patch.object(Config, "DATABASE_URL", ""):
            res = self.client.get("/api/v2/auth/config")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["pow_difficulty"], Config.POW_DIFFICULTY)
        self.assertEqual(data["max_failed_login_attempts"], Config.MAX_FAILED_LOGIN_ATTEMPTS)
        self.assertNotIn("secret", str(data).lower())

    def test_register_enrolls_encrypted_biometrics_and_rejects_duplicates(self):
        res = self._register_user()
        self.assertEqual(res.status_code, 201)
        body = res.json()
        self.assertTrue(body["biometric_enrolled"])
        self.assertEqual(body["user"]["username"], "synth_priya")
        self.assertNotIn("password_hash", body["user"])

        with self.SessionLocal() as db:
            user = db.query(User).filter(User.email == "priya@example.com").one()
            self.assertNotEqual(user.password_hash, "Password@123")
            profile = db.query(KeystrokeProfile).filter(KeystrokeProfile.user_id == user.id).one()
            self.assertNotIn("avg_dwell_ms", profile.protected_profile)
            decrypted = ks.unprotect_profile({"protected_profile": profile.protected_profile})
            self.assertIsNotNone(decrypted)
            self.assertAlmostEqual(decrypted["avg_dwell_ms"], 95.0, delta=1.0)
            log = db.query(KeystrokeLog).filter(KeystrokeLog.user_id == user.id).one()
            self.assertNotIn("priya@", log.email_attempt)

        dup = self._register_user()
        self.assertEqual(dup.status_code, 409)

    def test_login_issues_jwt_and_allows_me_and_profile_update(self):
        self._register_user()
        login_res = self._login_user("priya@example.com", "Password@123")
        self.assertEqual(login_res.status_code, 200)
        data = login_res.json()
        self.assertTrue(data["authenticated"])
        self.assertEqual(data["biometric_status"], "match")
        token = data["access_token"]

        headers = {"Authorization": f"Bearer {token}"}
        me_res = self.client.get("/api/v2/auth/me", headers=headers)
        self.assertEqual(me_res.status_code, 200)
        self.assertEqual(me_res.json()["user"]["email"], "priya@example.com")
        self.assertFalse(me_res.json()["user"]["profile_complete"])

        prof_res = self.client.put(
            "/api/v2/auth/profile",
            json={
                "full_name": "Priya Nair",
                "phone": "9876543210",
                "street_address": "12 MG Road",
                "city": "Tumkur",
                "country": "India",
                "bio": "Solar microgrid coordinator",
            },
            headers=headers,
        )
        self.assertEqual(prof_res.status_code, 200)
        self.assertTrue(prof_res.json()["profile_complete"])

    def test_failed_password_countdown_blocks_6h_and_auto_expires(self):
        self._register_user()

        r1 = self._login_user("priya@example.com", "WrongPass1")
        self.assertEqual(r1.status_code, 401)
        self.assertEqual(r1.json()["remaining_attempts"], 2)

        r2 = self._login_user("priya@example.com", "WrongPass2")
        self.assertEqual(r2.status_code, 401)
        self.assertEqual(r2.json()["remaining_attempts"], 1)

        r3 = self._login_user("priya@example.com", "WrongPass3")
        self.assertEqual(r3.status_code, 403)
        self.assertTrue(r3.json()["is_blocked"])
        first_blocked_until = r3.json()["blocked_until"]

        # Valid credentials must stay blocked without extending blocked_until
        while_blocked = self._login_user("priya@example.com", "Password@123")
        self.assertEqual(while_blocked.status_code, 403)
        self.assertEqual(while_blocked.json()["blocked_until"], first_blocked_until)

        # Simulate 6+ hours passing -> automatic expiry & reset of failed_login_attempts
        with self.SessionLocal() as db:
            blk = db.query(LoginBlock).one()
            blk.blocked_until = datetime.now(timezone.utc) - timedelta(minutes=5)
            db.commit()

        after_expiry = self._login_user("priya@example.com", "Password@123")
        self.assertEqual(after_expiry.status_code, 200)
        self.assertTrue(after_expiry.json()["authenticated"])

        with self.SessionLocal() as db:
            user = db.query(User).filter(User.email == "priya@example.com").one()
            self.assertEqual(user.failed_login_attempts, 0)

    def test_typos_uncertain_fallback_and_suspicious_keystroke_lockout(self):
        self._register_user(events=_key_events(count=8, dwell=95.0, flight=115.0))

        # Minor typo with normal rhythm succeeds without blocking
        typo_res = self._login_user(
            "priya@example.com",
            "Password@123",
            events=_key_events(count=8, dwell=98.0, flight=118.0, backspaces=1),
        )
        self.assertEqual(typo_res.status_code, 200)
        self.assertTrue(typo_res.json()["typo_detected"])

        # Moderate difference (distance ~1.81 in [1.5, 2.5)) -> 202 uncertain challenge + safe fallback login
        uncertain_res = self._login_user(
            "priya@example.com",
            "Password@123",
            events=_key_events(count=8, dwell=190.0, flight=240.0),
        )
        self.assertEqual(uncertain_res.status_code, 202)
        fb_token = uncertain_res.json()["fallback_token"]

        fb_ok = self._login_user(
            "priya@example.com",
            "Password@123",
            use_fallback=True,
            fallback_token=fb_token,
        )
        self.assertEqual(fb_ok.status_code, 200)
        self.assertEqual(fb_ok.json()["biometric_status"], "fallback")

        # Tampered fallback token fails cleanly
        fb_bad = self._login_user(
            "priya@example.com",
            "Password@123",
            use_fallback=True,
            fallback_token="tampered.fallback.token",
        )
        self.assertEqual(fb_bad.status_code, 401)

        # Extreme bot-like typing distance -> 6-hour security lockout + urgent alert
        bot_res = self._login_user(
            "priya@example.com",
            "Password@123",
            events=_key_events(count=8, dwell=10.0, flight=12.0),
        )
        self.assertEqual(bot_res.status_code, 403)
        self.assertTrue(bot_res.json()["is_blocked"])
        with self.SessionLocal() as db:
            notifs = db.query(Notification).all()
            self.assertTrue(any("suspicious keystroke" in n.message.lower() for n in notifs))

    def test_password_change_revokes_previous_jwt_via_token_version(self):
        self._register_user()
        old_login = self._login_user("priya@example.com", "Password@123")
        old_token = old_login.json()["access_token"]

        change_res = self.client.put(
            "/api/v2/auth/password",
            json={
                "current_password": "Password@123",
                "new_password": "NewStrong@456",
                "keystroke": {"events": _key_events()},
            },
            headers={"Authorization": f"Bearer {old_token}"},
        )
        self.assertEqual(change_res.status_code, 200)
        new_token = change_res.json()["access_token"]

        old_me = self.client.get("/api/v2/auth/me", headers={"Authorization": f"Bearer {old_token}"})
        self.assertEqual(old_me.status_code, 401)

        new_me = self.client.get("/api/v2/auth/me", headers={"Authorization": f"Bearer {new_token}"})
        self.assertEqual(new_me.status_code, 200)

    def test_rbac_guards_enforce_admin_only_unblock_and_reject_forged_jwt(self):
        self._register_user()
        with self.SessionLocal() as db:
            admin = User(
                username="sec_admin",
                email="secadmin@example.com",
                password_hash=hash_password("Admin@12345"),
                is_admin=True,
                profile_complete=True,
                token_version=1,
            )
            db.add(admin)
            db.commit()

        # Trigger lockout on priya
        for bad in ("Bad1", "Bad2", "Bad3"):
            self._login_user("priya@example.com", bad)

        # Create clean normal user arjun to test horizontal/vertical RBAC abuse
        self._register_user(username="synth_arjun", email="arjun@example.com", password="Password@123")
        arjun_token = self._login_user("arjun@example.com", "Password@123").json()["access_token"]

        with self.SessionLocal() as db:
            priya_id = db.query(User).filter(User.email == "priya@example.com").one().id

        # 1) Unauthenticated -> 401
        self.assertEqual(
            self.client.post(f"/api/v2/auth/admin/users/{priya_id}/unblock").status_code,
            401,
        )
        # 2) Wrong signing secret -> 401
        forged_jwt = jwt.encode({"sub": "999", "exp": 9999999999, "type": "access"}, "wrong-secret-key-for-test-only-32", algorithm="HS256")
        self.assertEqual(
            self.client.post(
                f"/api/v2/auth/admin/users/{priya_id}/unblock",
                headers={"Authorization": f"Bearer {forged_jwt}"},
            ).status_code,
            401,
        )
        # 3) Non-admin authenticated user -> 403 Forbidden
        self.assertEqual(
            self.client.post(
                f"/api/v2/auth/admin/users/{priya_id}/unblock",
                headers={"Authorization": f"Bearer {arjun_token}"},
            ).status_code,
            403,
        )

        # 4) Admin login -> 200 Unblock + AuditLog created + user restored
        admin_token = self._login_user("secadmin@example.com", "Admin@12345").json()["access_token"]
        unblock_res = self.client.post(
            f"/api/v2/auth/admin/users/{priya_id}/unblock",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        self.assertEqual(unblock_res.status_code, 200)
        self.assertEqual(unblock_res.json()["unblocked_count"], 1)

        with self.SessionLocal() as db:
            self.assertTrue(
                db.query(AuditLog).filter(AuditLog.action == "ADMIN_UNBLOCK_USER").count() >= 1
            )

        restored_res = self._login_user("priya@example.com", "Password@123")
        self.assertEqual(restored_res.status_code, 200)

    def test_rejects_bad_pow_and_invalid_register_schema(self):
        bad_pow = self.client.post(
            "/api/v2/auth/register",
            json={
                "username": "badpow",
                "email": "badpow@example.com",
                "password": "Password@123",
                "pow_nonce": 0,
                "keystroke": {"events": _key_events()},
            },
        )
        # Technically ~1/65536 chance nonce=0 matches difficulty=4; construct non-matching if ever needed
        if bad_pow.status_code == 201:
            self.skipTest("Nonce 0 accidentally matched PoW hash")
        self.assertEqual(bad_pow.status_code, 400)

        bad_schema = self.client.post(
            "/api/v2/auth/register",
            json={"username": "ab", "email": "not-an-email", "password": "123"},
        )
        self.assertEqual(bad_schema.status_code, 422)


if __name__ == "__main__":
    unittest.main()
