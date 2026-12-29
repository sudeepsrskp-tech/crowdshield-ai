"""Targeted regression suite proving fixes for confirmed CrowdShield AI 2.0 security vulnerabilities."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from alembic import command
from alembic.config import Config as AlembicConfig
from fastapi import Depends
from fastapi.testclient import TestClient
from PIL import Image
from web3.exceptions import TransactionNotFound
from werkzeug.security import generate_password_hash

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import keystroke as ks
from app import create_app
from config import Config
from fastapi_app.blockchain.verifier import SEPOLIA_CHAIN_ID, SepoliaVerifier
from fastapi_app.core.dependencies import (
    CurrentActor,
    create_actor_token,
    get_campaign_repository,
)
from fastapi_app.core.errors import BusinessValidationError
from fastapi_app.core.security import hash_password
from fastapi_app.db import (
    BlockchainRecord,
    Campaign,
    Document,
    DocumentFinding,
    Donation,
    LoginBlock,
    User,
    create_engine_for_url,
    create_session_factory,
    get_db,
)
from fastapi_app.documents.storage import PrivateStorage
from fastapi_app.documents.validator import validate_upload_bytes
from fastapi_app.main import create_fastapi_app
from fastapi_app.repositories.campaign_orm_repo import CampaignOrmRepository
from fastapi_app.repositories.document_repo import DocumentRepository
from fastapi_app.routers import auth as v2_auth_routes
from fastapi_app.services.document_service import DocumentService
from routes import auth as flask_auth_routes
from utils.rate_limit import SlidingWindowLimiter


def _solve_pow(sample: dict, email: str, difficulty: int = 4) -> int:
    payload = ks.payload_for_pow(sample, email)
    nonce = 0
    while True:
        ok, _ = ks.verify_pow(payload, nonce, difficulty=difficulty)
        if ok:
            return nonce
        nonce += 1


class SecurityAuditFixesTests(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "sec_audit_fixes.db"
        self.upload_dir = Path(self._tmpdir.name) / "private_uploads"
        self.db_url = f"sqlite:///{self.db_path.as_posix()}"

        self._env_patch = patch.dict(
            os.environ,
            {
                "JWT_SECRET_KEY": "synthetic-audit-fix-jwt-secret-32bytes!",
                "SECRET_KEY": "synthetic-audit-fix-app-secret-32bytes!",
                "DATABASE_URL": self.db_url,
                "TRUST_PROXY_HEADERS": "False",
            },
            clear=False,
        )
        self._env_patch.start()
        self._orig_cfg = {
            "DATABASE_URL": Config.DATABASE_URL,
            "PRIVATE_UPLOAD_DIR": Config.PRIVATE_UPLOAD_DIR,
            "TRUST_PROXY_HEADERS": Config.TRUST_PROXY_HEADERS,
            "PAYMENT_GATEWAY_MODE": Config.PAYMENT_GATEWAY_MODE,
            "RAZORPAY_VERIFY_PROVIDER_API": Config.RAZORPAY_VERIFY_PROVIDER_API,
        }
        Config.DATABASE_URL = self.db_url
        Config.PRIVATE_UPLOAD_DIR = str(self.upload_dir)
        Config.TRUST_PROXY_HEADERS = False
        Config.PAYMENT_GATEWAY_MODE = "sandbox"

        alembic_cfg = AlembicConfig(os.path.join(BACKEND_DIR, "alembic.ini"))
        alembic_cfg.set_main_option("sqlalchemy.url", self.db_url)
        command.upgrade(alembic_cfg, "head")

        self.engine = create_engine_for_url(self.db_url)
        self.SessionLocal = create_session_factory(self.db_url)
        self.SessionLocal.configure(bind=self.engine)

        self.v2_app = create_fastapi_app()

        def _override_get_db():
            db = self.SessionLocal()
            try:
                yield db
            except Exception:
                db.rollback()
                raise
            finally:
                db.close()

        self.v2_app.dependency_overrides[get_db] = _override_get_db
        self.v2_app.dependency_overrides[get_campaign_repository] = lambda db=Depends(get_db): CampaignOrmRepository(db=db)
        self.v2_client = TestClient(self.v2_app)

        flask_auth_routes._LOGIN_LIMITER.reset()
        v2_auth_routes._V2_LOGIN_LIMITER.reset()
        self.flask_app = create_app()
        self.flask_app.config["TESTING"] = True
        self.flask_client = self.flask_app.test_client()

        with self.SessionLocal() as db:
            creator = User(
                username="sec_creator",
                email="sec_creator@example.com",
                password_hash=hash_password("Pass@1234"),
                is_admin=False,
                profile_complete=True,
                token_version=1,
            )
            donor = User(
                username="sec_donor",
                email="sec_donor@example.com",
                password_hash=hash_password("Pass@1234"),
                is_admin=False,
                profile_complete=True,
                token_version=1,
            )
            db.add_all([creator, donor])
            db.flush()

            pending_camp = Campaign(
                title="Pending Creator Proof",
                description="Private campaign awaiting moderator verification.",
                goal_amount=Decimal("20000.00"),
                current_amount=Decimal("0.00"),
                currency="INR",
                creator_id=creator.id,
                status="pending",
                is_active=True,
            )
            approved_camp = Campaign(
                title="Approved Public Aid",
                description="Approved public crowdfunding campaign for testing.",
                goal_amount=Decimal("50000.00"),
                current_amount=Decimal("0.00"),
                currency="INR",
                creator_id=creator.id,
                status="approved",
                is_active=True,
            )
            db.add_all([pending_camp, approved_camp])
            db.commit()

            self.creator_id = creator.id
            self.donor_id = donor.id
            self.pending_camp_id = pending_camp.id
            self.approved_camp_id = approved_camp.id

    def tearDown(self):
        flask_auth_routes._LOGIN_LIMITER.reset()
        v2_auth_routes._V2_LOGIN_LIMITER.reset()
        for k, v in self._orig_cfg.items():
            setattr(Config, k, v)
        self.v2_app.dependency_overrides.clear()
        self.engine.dispose()
        self._tmpdir.cleanup()
        self._env_patch.stop()

    def test_spoofed_xff_does_not_bypass_rate_limit_and_limiter_bounds_memory(self):
        self.flask_app.config["ENFORCE_SECURITY_GUARDS"] = True
        sample = ks.empty_features()
        nonce = _solve_pow(sample, "sec_donor@example.com", Config.POW_DIFFICULTY)

        # Rotate X-Forwarded-For on every failed attempt; default TRUST_PROXY_HEADERS=False still throttles peer IP.
        for idx in range(25):
            with patch("routes.auth.query_db", return_value=None):
                res = self.flask_client.post(
                    "/api/auth/login",
                    headers={"X-Forwarded-For": f"198.51.100.{idx + 1}"},
                    json={
                        "email": "sec_donor@example.com",
                        "password": "WrongPassword1!",
                        "keystroke": {"features": sample},
                        "pow_nonce": nonce,
                    },
                )
            self.assertEqual(res.status_code, 401)

        with patch("routes.auth.query_db", return_value=None):
            blocked = self.flask_client.post(
                "/api/auth/login",
                headers={"X-Forwarded-For": "203.0.113.99"},
                json={
                    "email": "sec_donor@example.com",
                    "password": "WrongPassword1!",
                    "keystroke": {"features": sample},
                    "pow_nonce": nonce,
                },
            )
        self.assertEqual(blocked.status_code, 429)

        # FastAPI v2 login limiter also ignores spoofed X-Forwarded-For when TRUST_PROXY_HEADERS=False
        v2_nonce = _solve_pow(sample, "unknown@example.com", Config.POW_DIFFICULTY)
        for idx in range(25):
            r_v2 = self.v2_client.post(
                "/api/v2/auth/login",
                headers={"X-Forwarded-For": f"192.0.2.{idx + 1}"},
                json={"email": "unknown@example.com", "password": "WrongPassword1!", "pow_nonce": v2_nonce},
            )
            self.assertEqual(r_v2.status_code, 401)
        blocked_v2 = self.v2_client.post(
            "/api/v2/auth/login",
            headers={"X-Forwarded-For": "203.0.113.200"},
            json={"email": "unknown@example.com", "password": "WrongPassword1!", "pow_nonce": v2_nonce},
        )
        self.assertEqual(blocked_v2.status_code, 429)

        # Bounded key map prevents unbounded memory growth under flooded key cardinality
        limiter = SlidingWindowLimiter(max_requests=2, window_seconds=60, max_keys=100)
        for i in range(250):
            limiter.allow(f"key-{i}")
        self.assertLessEqual(len(limiter._hits), 100)

    def test_revoked_and_blocked_jwts_rejected_on_v2_campaign_routes(self):
        actor_token = create_actor_token(
            CurrentActor(
                user_id=self.creator_id,
                username="sec_creator",
                is_admin=False,
                profile_complete=True,
                token_version=1,
            )
        )
        headers = {"Authorization": f"Bearer {actor_token}"}

        # Works initially
        self.assertEqual(self.v2_client.get(f"/api/v2/campaigns/{self.pending_camp_id}", headers=headers).status_code, 200)

        # Simulate password rotation (token_version -> 2)
        with self.SessionLocal() as db:
            u = db.get(User, self.creator_id)
            u.token_version = 2
            db.commit()

        self.assertEqual(self.v2_client.get(f"/api/v2/campaigns/{self.pending_camp_id}", headers=headers).status_code, 401)
        self.assertEqual(
            self.v2_client.post(
                "/api/v2/campaigns",
                headers=headers,
                json={"title": "After Revoke", "description": "Must be denied with 401.", "goal_amount": 5000},
            ).status_code,
            401,
        )
        self.assertEqual(self.v2_client.get(f"/api/v2/campaigns/{self.pending_camp_id}/blockchain", headers=headers).status_code, 401)

        # Current token_version=2, but active 6-hour security block -> 403 BlockedAccountError everywhere
        v2_token = create_actor_token(
            CurrentActor(
                user_id=self.creator_id,
                username="sec_creator",
                is_admin=False,
                profile_complete=True,
                token_version=2,
            )
        )
        v2_headers = {"Authorization": f"Bearer {v2_token}"}
        with self.SessionLocal() as db:
            db.add(
                LoginBlock(
                    user_id=self.creator_id,
                    reason="security_lockout",
                    blocked_until=datetime.now(timezone.utc) + timedelta(hours=4),
                    unblocked_early=False,
                )
            )
            db.commit()

        self.assertEqual(self.v2_client.get(f"/api/v2/campaigns/{self.pending_camp_id}", headers=v2_headers).status_code, 403)
        self.assertEqual(
            self.v2_client.post(
                "/api/v2/campaigns",
                headers=v2_headers,
                json={"title": "While Blocked", "description": "Must be denied with 403.", "goal_amount": 5000},
            ).status_code,
            403,
        )
        self.assertEqual(self.v2_client.get(f"/api/v2/campaigns/{self.pending_camp_id}/blockchain", headers=v2_headers).status_code, 403)

    def test_flask_campaign_detail_validates_live_session_for_private_campaigns(self):
        self.flask_app.config["ENFORCE_LIVE_SESSION_CHECK"] = True
        with self.flask_client.session_transaction() as sess:
            sess["user_id"] = 99
            sess["is_admin"] = True
            sess["token_version"] = 1

        pending_row = {
            "id": 77,
            "creator_id": 5,
            "creator_name": "someone",
            "title": "Hidden Pending",
            "description": "Pending private campaign",
            "goal_amount": 5000.0,
            "current_amount": 0.0,
            "currency": "INR",
            "status": "pending",
            "is_active": 1,
            "donation_count": 0,
            "total_donation_count": 0,
            "payment_count": 0,
            "blockchain_tx_count": 0,
        }
        # First query_db fetches campaign, second inside validate_flask_live_session sees rotated token_version=2
        with patch("routes.campaigns.query_db", return_value=pending_row), patch(
            "utils.decorators.query_db", return_value={"id": 99, "is_admin": 1, "token_version": 2}
        ):
            res = self.flask_client.get("/api/campaigns/77")
        self.assertEqual(res.status_code, 404)

    def test_mass_assignment_and_nan_inf_inputs_rejected(self):
        token = create_actor_token(
            CurrentActor(user_id=self.creator_id, username="sec_creator", is_admin=False, profile_complete=True, token_version=1)
        )
        headers = {"Authorization": f"Bearer {token}"}

        # Extra privilege-escalation fields rejected cleanly (422)
        self.assertEqual(
            self.v2_client.post(
                "/api/v2/campaigns",
                headers=headers,
                json={"title": "Mass Assign", "description": "Testing extra forbidden fields.", "goal_amount": 5000, "status": "approved"},
            ).status_code,
            422,
        )
        self.assertEqual(
            self.v2_client.put(
                "/api/v2/auth/profile",
                headers=headers,
                json={"full_name": "Safe Name", "is_admin": True},
            ).status_code,
            422,
        )

        # NaN / Infinity rejected in FastAPI payments and campaigns
        nan_order = self.v2_client.post(
            "/api/v2/payments/create-order",
            headers=headers,
            content=json.dumps({"campaign_id": self.approved_camp_id, "amount": float("nan")}),
        )
        self.assertEqual(nan_order.status_code, 422)
        inf_camp = self.v2_client.post(
            "/api/v2/campaigns",
            headers=headers,
            content=json.dumps({"title": "Inf Goal", "description": "Testing infinite goal rejection.", "goal_amount": float("inf")}),
        )
        self.assertEqual(inf_camp.status_code, 422)

        # NaN rejected in Flask /api/payments/create-order and /api/campaigns
        with self.flask_client.session_transaction() as sess:
            sess["user_id"] = self.donor_id
            sess["is_admin"] = False
        flask_nan_pay = self.flask_client.post(
            "/api/payments/create-order",
            data='{"campaign_id": 1, "amount": NaN, "payment_method": "upi"}',
            content_type="application/json",
        )
        self.assertEqual(flask_nan_pay.status_code, 400)
        with patch("routes.campaigns.query_db", return_value={"profile_complete": 1, "is_admin": 0}):
            flask_nan_camp = self.flask_client.post(
                "/api/campaigns",
                data='{"title": "NaN Goal", "description": "Reject NaN goal safely.", "goal_amount": NaN}',
                content_type="application/json",
            )
        self.assertEqual(flask_nan_camp.status_code, 400)

    def test_cancelled_payment_cannot_be_settled_and_failed_blockchain_never_saves_hash(self):
        headers = {
            "Authorization": f"Bearer {create_actor_token(CurrentActor(user_id=self.donor_id, username='sec_donor', is_admin=False, profile_complete=True, token_version=1))}"
        }
        order = self.v2_client.post(
            "/api/v2/payments/create-order",
            headers=headers,
            json={"campaign_id": self.approved_camp_id, "amount": 500, "payment_method": "upi"},
        ).json()
        sim = self.v2_client.post(
            "/api/v2/payments/sandbox/simulate",
            headers=headers,
            json={"order_id": order["order_id"], "outcome": "captured"},
        ).json()
        cancel_res = self.v2_client.post(
            "/api/v2/payments/cancel",
            headers=headers,
            json={"order_id": order["order_id"]},
        )
        self.assertEqual(cancel_res.status_code, 200)

        # Replay verify after cancel must fail with 409 Conflict!
        replay_res = self.v2_client.post(
            "/api/v2/payments/verify",
            headers=headers,
            json={
                "razorpay_order_id": order["order_id"],
                "razorpay_payment_id": sim["razorpay_payment_id"],
                "razorpay_signature": sim["razorpay_signature"],
            },
        )
        self.assertEqual(replay_res.status_code, 409)

        # Valid order whose blockchain.store_donation reverts (success=False with tx_hash) must NOT store tx_hash!
        order2 = self.v2_client.post(
            "/api/v2/payments/create-order",
            headers=headers,
            json={"campaign_id": self.approved_camp_id, "amount": 600, "payment_method": "upi"},
        ).json()
        sim2 = self.v2_client.post(
            "/api/v2/payments/sandbox/simulate",
            headers=headers,
            json={"order_id": order2["order_id"], "outcome": "captured"},
        ).json()
        with patch(
            "fastapi_app.services.payment_service.blockchain.store_donation",
            return_value={"success": False, "tx_hash": "0x" + "e" * 64, "error": "reverted"},
        ):
            ok_pay = self.v2_client.post(
                "/api/v2/payments/verify",
                headers=headers,
                json={
                    "razorpay_order_id": order2["order_id"],
                    "razorpay_payment_id": sim2["razorpay_payment_id"],
                    "razorpay_signature": sim2["razorpay_signature"],
                },
            )
        self.assertEqual(ok_pay.status_code, 201)
        self.assertEqual(ok_pay.json()["blockchain"]["tx_hash"], "")
        with self.SessionLocal() as db:
            don = db.get(Donation, ok_pay.json()["donation_id"])
            self.assertEqual(don.tx_hash, "")
            self.assertEqual(db.query(BlockchainRecord).count(), 0)

    def test_image_pixel_bomb_blocked_and_ocr_exception_no_unboundlocalerror(self):
        buf = io.BytesIO()
        Image.new("RGB", (64, 64), color=(255, 255, 255)).save(buf, format="PNG")
        valid_png = buf.getvalue()

        with patch("fastapi_app.documents.validator._MAX_IMAGE_PIXELS", 100):
            with self.assertRaises(BusinessValidationError) as ctx:
                validate_upload_bytes(
                    filename="bomb.png",
                    content_type="image/png",
                    raw_bytes=valid_png,
                    max_bytes=5 * 1024 * 1024,
                )
            self.assertEqual(ctx.exception.code, "image_dimensions_too_large")

        with self.SessionLocal() as db:
            doc = Document(
                campaign_id=self.pending_camp_id,
                uploaded_by=self.creator_id,
                original_filename="broken.pdf",
                storage_key="campaigns/1/broken.pdf",
                mime_type="application/pdf",
                file_size_bytes=120,
                sha256_hash="0" * 64,
                ocr_status="pending",
            )
            db.add(doc)
            db.commit()
            db.refresh(doc)

            svc = DocumentService(
                repo=DocumentRepository(db),
                storage=PrivateStorage(self.upload_dir),
            )
            with patch.object(svc.storage, "read_bytes", side_effect=RuntimeError("corrupt storage")):
                finding = svc.process_document(document_id=doc.id, actor_id=self.creator_id)
            self.assertEqual(finding.review_status, "uncertain")
            db.refresh(doc)
            self.assertEqual(doc.ocr_status, "failed")

    def test_sepolia_verifier_distinguishes_nonexistent_hash_from_mempool_pending(self):
        class _EthNotFoundEverywhere:
            chain_id = SEPOLIA_CHAIN_ID
            block_number = 7000000

            def get_transaction_receipt(self, _h):
                raise TransactionNotFound("no receipt")

            def get_transaction(self, _h):
                raise TransactionNotFound("no tx")

        class _EthMempoolPending:
            chain_id = SEPOLIA_CHAIN_ID
            block_number = 7000000

            def get_transaction_receipt(self, _h):
                raise TransactionNotFound("no receipt")

            def get_transaction(self, _h):
                return {"hash": _h, "blockNumber": None}

        class _W3:
            def __init__(self, eth_obj):
                self.eth = eth_obj

            def is_connected(self):
                return True

        verifier_missing = SepoliaVerifier(
            contract_address="0x1234567890abcdef1234567890abcdef12345678",
            w3=_W3(_EthNotFoundEverywhere()),
        )
        res_missing = verifier_missing.verify_transaction(tx_hash="0x" + "d" * 64)
        self.assertEqual(res_missing["verification_status"], "failed")
        self.assertIn("not found", res_missing["message"].lower())

        verifier_pending = SepoliaVerifier(
            contract_address="0x1234567890abcdef1234567890abcdef12345678",
            w3=_W3(_EthMempoolPending()),
        )
        res_pending = verifier_pending.verify_transaction(tx_hash="0x" + "a" * 64)
        self.assertEqual(res_pending["verification_status"], "pending")

    def test_env_example_contains_no_personal_credentials(self):
        raw = (Path(BACKEND_DIR) / ".env.example").read_text(encoding="utf-8")
        self.assertNotIn("Sudeep@123", raw)
        self.assertNotIn("rzp_live_", raw)

    def test_payment_secrets_stay_isolated_across_sandbox_live_and_auth(self):
        import payment_gateway as pg
        from fastapi_app.core.config import get_internal_signing_secret, get_sandbox_payment_secret
        from fastapi_app.core.gateway_adapter import PaymentGatewayAdapter

        headers = {
            "Authorization": f"Bearer {create_actor_token(CurrentActor(user_id=self.donor_id, username='sec_donor', is_admin=False, profile_complete=True, token_version=1))}"
        }
        with patch.object(Config, "SECRET_KEY", "test_app_key_0000"), \
             patch.object(Config, "JWT_SECRET_KEY", "test_jwt_key_0000"), \
             patch.object(Config, "SANDBOX_PAYMENT_SECRET", "test_sbx_key_0000"), \
             patch.object(Config, "RAZORPAY_KEY_ID", "rzp_test_00000000"), \
             patch.object(Config, "RAZORPAY_KEY_SECRET", "test_rzp_key_0000"), \
             patch.object(Config, "RAZORPAY_WEBHOOK_SECRET", "test_hook_key_0000"):

            # 1) Sandbox secret accessor and internal auth secret accessor are strictly separate
            self.assertEqual(get_internal_signing_secret(), b"test_app_key_0000")
            self.assertEqual(get_sandbox_payment_secret(), "test_sbx_key_0000")
            self.assertEqual(pg.get_signing_secret(), "test_sbx_key_0000")
            with self.SessionLocal() as db:
                self.assertEqual(PaymentGatewayAdapter(db).get_signing_secret(), "test_sbx_key_0000")

            # 2) Mixing SANDBOX_PAYMENT_SECRET with SECRET_KEY is rejected fail-closed (503)
            real_order_id = self.v2_client.post(
                "/api/v2/payments/create-order",
                headers=headers,
                json={"campaign_id": self.approved_camp_id, "amount": 250, "payment_method": "upi"},
            ).json()["order_id"]
            with patch.object(Config, "SANDBOX_PAYMENT_SECRET", "test_app_key_0000"):
                st = pg.get_gateway_status()
                self.assertFalse(st["configured"])
                self.assertIn("must not match", st["configuration_message"])

                sim_bad = self.v2_client.post(
                    "/api/v2/payments/sandbox/simulate",
                    headers=headers,
                    json={"order_id": real_order_id, "outcome": "captured"},
                )
                self.assertEqual(sim_bad.status_code, 503)
                self.assertEqual(sim_bad.json()["code"], "secret_separation_violation")

            # 3) Switching to razorpay mode switches signing secret cleanly & blocks mixing with webhook secret
            with patch.object(Config, "PAYMENT_GATEWAY_MODE", "razorpay"):
                self.assertEqual(pg.get_signing_secret(), "test_rzp_key_0000")

                # Sandbox order/payment IDs rejected cleanly when live/Razorpay mode active
                v2_sbx_reject = self.v2_client.post(
                    "/api/v2/payments/verify",
                    headers=headers,
                    json={
                        "razorpay_order_id": "sbx_order_demo1",
                        "razorpay_payment_id": "sbx_pay_demo1",
                        "razorpay_signature": "deadbeef" * 8,
                    },
                )
                self.assertEqual(v2_sbx_reject.status_code, 400)
                self.assertEqual(v2_sbx_reject.json()["code"], "sandbox_id_rejected_in_live_mode")

                with self.flask_client.session_transaction() as sess:
                    sess["user_id"] = self.donor_id
                flask_sbx_reject = self.flask_client.post(
                    "/api/payments/verify",
                    json={
                        "razorpay_order_id": "sbx_order_demo1",
                        "razorpay_payment_id": "sbx_pay_demo1",
                        "razorpay_signature": "deadbeef" * 8,
                    },
                )
                self.assertEqual(flask_sbx_reject.status_code, 400)
                self.assertEqual(flask_sbx_reject.get_json()["code"], "sandbox_id_rejected_in_live_mode")

                with patch.object(Config, "RAZORPAY_WEBHOOK_SECRET", "test_rzp_key_0000"):
                    self.assertFalse(pg.get_gateway_status()["configured"])
                    ok, msg, code = pg.verify_checkout_signature("order_1", "pay_1", "sig")
                    self.assertFalse(ok)
                    self.assertEqual(code, 503)
                    self.assertIn("distinct", msg)


if __name__ == "__main__":
    unittest.main()
