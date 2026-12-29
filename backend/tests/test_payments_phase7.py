"""Phase 7 tests: Campaign CRUD, INR server orders, HMAC verify, webhooks, concurrency & refunds."""

from decimal import Decimal
import hashlib
import hmac
import json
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
from fastapi_app.core.dependencies import (
    CurrentActor,
    create_actor_token,
    get_campaign_repository,
)
from fastapi_app.core.security import hash_password
from fastapi_app.db import (
    AuditLog,
    Campaign,
    Donation,
    FraudRiskEvent,
    PaymentTransaction,
    RiskAssessment,
    User,
    create_engine_for_url,
    create_session_factory,
    get_db,
)
from fastapi_app.main import create_fastapi_app
from fastapi_app.repositories.campaign_orm_repo import CampaignOrmRepository


class PaymentsPhase7Tests(unittest.TestCase):
    def setUp(self):
        self._env_patch = patch.dict(
            os.environ,
            {
                "JWT_SECRET_KEY": "synthetic-phase7-jwt-test-secret-32bytes!",
                "SECRET_KEY": "synthetic-phase7-app-secret-key-32bytes!!",
            },
            clear=False,
        )
        self._env_patch.start()

        self._orig_gateway = {
            "PAYMENT_GATEWAY_MODE": Config.PAYMENT_GATEWAY_MODE,
            "ALLOW_SANDBOX_IN_PRODUCTION": Config.ALLOW_SANDBOX_IN_PRODUCTION,
            "SANDBOX_PAYMENT_SECRET": Config.SANDBOX_PAYMENT_SECRET,
            "RAZORPAY_KEY_ID": Config.RAZORPAY_KEY_ID,
            "RAZORPAY_KEY_SECRET": Config.RAZORPAY_KEY_SECRET,
            "RAZORPAY_WEBHOOK_SECRET": Config.RAZORPAY_WEBHOOK_SECRET,
            "BLOCKCHAIN_ENABLED": Config.BLOCKCHAIN_ENABLED,
        }
        Config.PAYMENT_GATEWAY_MODE = "sandbox"
        Config.ALLOW_SANDBOX_IN_PRODUCTION = True
        Config.SANDBOX_PAYMENT_SECRET = "synthetic-local-sandbox-secret-key-99"
        Config.RAZORPAY_WEBHOOK_SECRET = "synthetic-rzp-webhook-secret-key-99"
        Config.BLOCKCHAIN_ENABLED = False

        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "phase7_payments.db"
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

        with self.SessionLocal() as db:
            admin = User(
                username="admin_p7",
                email="admin_p7@example.com",
                password_hash=hash_password("Admin@123"),
                is_admin=True,
                profile_complete=True,
                token_version=1,
            )
            creator = User(
                username="creator_p7",
                email="creator_p7@example.com",
                password_hash=hash_password("Pass@123"),
                is_admin=False,
                profile_complete=True,
                full_name="Meera Creator",
                phone="9876543210",
                street_address="10 Anna Salai",
                city="Chennai",
                country="India",
                token_version=1,
            )
            donor = User(
                username="donor_p7",
                email="donor_p7@example.com",
                password_hash=hash_password("Pass@123"),
                is_admin=False,
                profile_complete=True,
                full_name="Karan Donor",
                phone="9123456780",
                street_address="42 MG Road",
                city="Bengaluru",
                country="India",
                token_version=1,
            )
            incomplete_donor = User(
                username="inc_p7",
                email="inc_p7@example.com",
                password_hash=hash_password("Pass@123"),
                is_admin=False,
                profile_complete=False,
                token_version=1,
            )
            db.add_all([admin, creator, donor, incomplete_donor])
            db.flush()

            approved_camp = Campaign(
                title="Solar School Pumps",
                description="Clean solar water pumps for five village primary schools.",
                goal_amount=Decimal("10000.00"),
                current_amount=Decimal("0.00"),
                currency="INR",
                creator_id=creator.id,
                status="approved",
                is_active=True,
            )
            pending_camp = Campaign(
                title="Pending Lab Equipment",
                description="Microscopes and chemistry kits awaiting moderator approval.",
                goal_amount=Decimal("5000.00"),
                current_amount=Decimal("0.00"),
                currency="INR",
                creator_id=creator.id,
                status="pending",
                is_active=True,
            )
            usd_camp = Campaign(
                title="Legacy USD Relief",
                description="Historical USD campaign preserved accurately.",
                goal_amount=Decimal("100.00"),
                current_amount=Decimal("0.00"),
                currency="USD",
                creator_id=creator.id,
                status="approved",
                is_active=True,
            )
            small_goal_camp = Campaign(
                title="Compact First Aid Box",
                description="Exact 500 INR micro goal for concurrent donation guard test.",
                goal_amount=Decimal("500.00"),
                current_amount=Decimal("0.00"),
                currency="INR",
                creator_id=creator.id,
                status="approved",
                is_active=True,
            )
            db.add_all([approved_camp, pending_camp, usd_camp, small_goal_camp])
            db.commit()

            self.admin_id = admin.id
            self.creator_id = creator.id
            self.donor_id = donor.id
            self.incomplete_id = incomplete_donor.id
            self.approved_camp_id = approved_camp.id
            self.pending_camp_id = pending_camp.id
            self.usd_camp_id = usd_camp.id
            self.small_camp_id = small_goal_camp.id

        self.admin_headers = self._auth_headers(self.admin_id, "admin_p7", is_admin=True, profile_complete=True)
        self.creator_headers = self._auth_headers(self.creator_id, "creator_p7", is_admin=False, profile_complete=True)
        self.donor_headers = self._auth_headers(self.donor_id, "donor_p7", is_admin=False, profile_complete=True)
        self.inc_headers = self._auth_headers(self.incomplete_id, "inc_p7", is_admin=False, profile_complete=False)

    def tearDown(self):
        for k, v in self._orig_gateway.items():
            setattr(Config, k, v)
        self.app.dependency_overrides.clear()
        self.engine.dispose()
        self._tmpdir.cleanup()
        self._env_patch.stop()

    @staticmethod
    def _auth_headers(user_id: int, username: str, *, is_admin: bool, profile_complete: bool) -> dict[str, str]:
        token = create_actor_token(
            CurrentActor(
                user_id=user_id,
                username=username,
                is_admin=is_admin,
                profile_complete=profile_complete,
                token_version=1,
            )
        )
        return {"Authorization": f"Bearer {token}"}

    def test_payment_config_returns_inr_without_secrets_or_db(self):
        with patch.dict(os.environ, {"DATABASE_URL": ""}, clear=False), patch.object(Config, "DATABASE_URL", ""):
            res = self.client.get("/api/v2/payments/config")
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["currency"], "INR")
        self.assertEqual(body["symbol"], "₹")
        self.assertEqual(body["locale"], "en-IN")
        self.assertTrue(body["configured"])
        self.assertEqual({m["id"] for m in body["supported_methods"]}, {"upi", "card", "netbanking", "wallet"})
        self.assertNotIn("secret", str(body).lower())

    def test_campaign_crud_mine_update_delete_and_admin_review(self):
        # /mine must appear before /{id} and return all creator campaigns regardless of status
        mine_res = self.client.get("/api/v2/campaigns/mine", headers=self.creator_headers)
        self.assertEqual(mine_res.status_code, 200)
        self.assertEqual(mine_res.json()["count"], 4)

        # Donor cannot edit creator's pending campaign (403)
        forbidden_put = self.client.put(
            f"/api/v2/campaigns/{self.pending_camp_id}",
            json={"title": "Hijacked Title", "description": "Valid length description text.", "goal_amount": 5000},
            headers=self.donor_headers,
        )
        self.assertEqual(forbidden_put.status_code, 403)

        # Creator edits pending campaign -> succeeds
        ok_put = self.client.put(
            f"/api/v2/campaigns/{self.pending_camp_id}",
            json={
                "title": "Updated Lab Equipment",
                "description": "Updated clean microscope description for village school.",
                "goal_amount": 6000,
            },
            headers=self.creator_headers,
        )
        self.assertEqual(ok_put.status_code, 200)
        self.assertEqual(ok_put.json()["campaign"]["goal_amount_inr"], 6000.0)

        # Non-admin cannot approve campaign (403)
        non_admin_app = self.client.post(
            f"/api/v2/admin/campaigns/{self.pending_camp_id}/approve",
            headers=self.creator_headers,
        )
        self.assertEqual(non_admin_app.status_code, 403)

        # Admin approves -> approved, audited, and locked against edit (400)
        admin_app = self.client.post(
            f"/api/v2/admin/campaigns/{self.pending_camp_id}/approve",
            headers=self.admin_headers,
        )
        self.assertEqual(admin_app.status_code, 200)
        self.assertEqual(admin_app.json()["campaign"]["status"], "approved")

        locked_put = self.client.put(
            f"/api/v2/campaigns/{self.pending_camp_id}",
            json={"title": "Late Edit", "description": "Approved campaign cannot be edited.", "goal_amount": 7000},
            headers=self.creator_headers,
        )
        self.assertEqual(locked_put.status_code, 400)

        # Creator deletes campaign that has zero donations
        del_res = self.client.delete(
            f"/api/v2/campaigns/{self.pending_camp_id}",
            headers=self.creator_headers,
        )
        self.assertEqual(del_res.status_code, 200)

    def test_missing_razorpay_keys_returns_503_and_rejects_raw_card_fields(self):
        # Reject raw card / CVV / PIN immediately with 400 sensitive_payment_data_rejected
        card_res = self.client.post(
            "/api/v2/payments/create-order",
            json={
                "campaign_id": self.approved_camp_id,
                "amount": 500,
                "payment_method": "card",
                "currency": "INR",
                "card_number": "4111111111111111",
                "cvv": "123",
            },
            headers=self.donor_headers,
        )
        self.assertEqual(card_res.status_code, 400)
        self.assertEqual(card_res.json()["code"], "sensitive_payment_data_rejected")

        # Non-INR rejected cleanly
        usd_res = self.client.post(
            "/api/v2/payments/create-order",
            json={"campaign_id": self.approved_camp_id, "amount": 500, "currency": "USD"},
            headers=self.donor_headers,
        )
        self.assertEqual(usd_res.status_code, 400)

        # Switch to Razorpay mode without keys -> explicit 503 with missing credentials
        Config.PAYMENT_GATEWAY_MODE = "razorpay"
        Config.RAZORPAY_KEY_ID = "rzp_test_YOUR_KEY_ID"
        Config.RAZORPAY_KEY_SECRET = "YOUR_RAZORPAY_KEY_SECRET"
        unconf_res = self.client.post(
            "/api/v2/payments/create-order",
            json={"campaign_id": self.approved_camp_id, "amount": 500, "payment_method": "upi"},
            headers=self.donor_headers,
        )
        self.assertEqual(unconf_res.status_code, 503)
        self.assertEqual(unconf_res.json()["code"], "gateway_not_configured")
        self.assertIn("RAZORPAY_KEY_ID", unconf_res.json()["missing_credentials"])

    def test_sandbox_end_to_end_inr_payment_idempotency_and_refund(self):
        # Incomplete profile rejected from creating payment order (403)
        inc_res = self.client.post(
            "/api/v2/payments/create-order",
            json={"campaign_id": self.approved_camp_id, "amount": 500, "payment_method": "upi"},
            headers=self.inc_headers,
        )
        self.assertEqual(inc_res.status_code, 403)

        # Direct donate without verified signature fails cleanly (400)
        direct_donate = self.client.post(
            f"/api/v2/campaigns/{self.approved_camp_id}/donate",
            json={"amount": 500},
            headers=self.donor_headers,
        )
        self.assertEqual(direct_donate.status_code, 400)
        self.assertEqual(direct_donate.json()["code"], "payment_verification_required")

        # 1) Create server order (paise computed strictly backend-side)
        order_res = self.client.post(
            "/api/v2/payments/create-order",
            json={"campaign_id": self.approved_camp_id, "amount": 1500, "payment_method": "upi"},
            headers=self.donor_headers,
        )
        self.assertEqual(order_res.status_code, 201)
        order = order_res.json()
        self.assertEqual(order["amount_paise"], 150000)
        self.assertEqual(order["currency"], "INR")
        order_id = order["order_id"]
        payment_id = order["payment_id"]

        # 2) Simulate captured provider outcome server-side
        sim_res = self.client.post(
            "/api/v2/payments/sandbox/simulate",
            json={"order_id": order_id, "outcome": "captured", "payment_method": "upi"},
            headers=self.donor_headers,
        )
        self.assertEqual(sim_res.status_code, 200)
        sim = sim_res.json()

        # 3) Forged signature must fail 401
        bad_verify = self.client.post(
            "/api/v2/payments/verify",
            json={
                "razorpay_order_id": order_id,
                "razorpay_payment_id": sim["razorpay_payment_id"],
                "razorpay_signature": "forged_signature",
            },
            headers=self.donor_headers,
        )
        self.assertEqual(bad_verify.status_code, 401)

        # 4) Valid signature verifies and atomically credits campaign
        ok_verify = self.client.post(
            "/api/v2/payments/verify",
            json={
                "razorpay_order_id": order_id,
                "razorpay_payment_id": sim["razorpay_payment_id"],
                "razorpay_signature": sim["razorpay_signature"],
            },
            headers=self.donor_headers,
        )
        self.assertEqual(ok_verify.status_code, 201)
        vbody = ok_verify.json()
        self.assertEqual(vbody["payment_status"], "paid")
        self.assertEqual(vbody["campaign_current_amount"], 1500.0)

        # 5) Duplicate verify is idempotent (200 already_verified) without double-crediting!
        dup_verify = self.client.post(
            "/api/v2/payments/verify",
            json={
                "razorpay_order_id": order_id,
                "razorpay_payment_id": sim["razorpay_payment_id"],
                "razorpay_signature": sim["razorpay_signature"],
            },
            headers=self.donor_headers,
        )
        self.assertEqual(dup_verify.status_code, 200)
        self.assertTrue(dup_verify.json()["already_verified"])
        self.assertEqual(dup_verify.json()["campaign_current_amount"], 1500.0)

        with self.SessionLocal() as db:
            self.assertEqual(db.query(RiskAssessment).count(), 1)
            self.assertFalse(db.query(RiskAssessment).first().is_calibrated)
            self.assertEqual(db.get(Campaign, self.approved_camp_id).current_amount, Decimal("1500.00"))

        # Check donor endpoints & delete blocked on funded campaign
        self.assertEqual(len(self.client.get("/api/v2/payments/mine", headers=self.donor_headers).json()), 1)
        self.assertEqual(len(self.client.get("/api/v2/donations/mine", headers=self.donor_headers).json()), 1)
        self.assertEqual(len(self.client.get("/api/v2/donations/stats", headers=self.donor_headers).json()), 1)
        self.assertEqual(
            self.client.delete(f"/api/v2/campaigns/{self.approved_camp_id}", headers=self.creator_headers).status_code,
            400,
        )

        # 6) Non-admin refund blocked (403); admin refund deducts balance back to 0.00
        self.assertEqual(
            self.client.post(f"/api/v2/admin/payments/{payment_id}/refund", headers=self.donor_headers).status_code,
            403,
        )
        refund_res = self.client.post(
            f"/api/v2/admin/payments/{payment_id}/refund",
            json={"reason": "Donor requested reversal"},
            headers=self.admin_headers,
        )
        self.assertEqual(refund_res.status_code, 200)
        self.assertTrue(refund_res.json()["refunded"])
        self.assertEqual(refund_res.json()["deducted_amount"], 1500.0)

        with self.SessionLocal() as db:
            self.assertEqual(db.get(Campaign, self.approved_camp_id).current_amount, Decimal("0.00"))
            self.assertEqual(db.query(Donation).first().payment_status, "refunded")
            self.assertEqual(len(self.client.get("/api/v2/donations/stats", headers=self.donor_headers).json()), 0)

    def test_pending_sync_cancel_failure_and_concurrent_goal_guard(self):
        # Pending -> 202 on verify -> capture -> 201 on sync
        o1 = self.client.post(
            "/api/v2/payments/create-order",
            json={"campaign_id": self.small_camp_id, "amount": 500, "payment_method": "netbanking"},
            headers=self.donor_headers,
        ).json()
        # Concurrent order created against same 500 INR goal BEFORE o1 settles
        o2 = self.client.post(
            "/api/v2/payments/create-order",
            json={"campaign_id": self.small_camp_id, "amount": 500, "payment_method": "upi"},
            headers=self.creator_headers,
        ).json()

        p_sim = self.client.post(
            "/api/v2/payments/sandbox/simulate",
            json={"order_id": o1["order_id"], "outcome": "pending"},
            headers=self.donor_headers,
        ).json()
        pending_verify = self.client.post(
            "/api/v2/payments/verify",
            json={
                "razorpay_order_id": o1["order_id"],
                "razorpay_payment_id": p_sim["razorpay_payment_id"],
                "razorpay_signature": p_sim["razorpay_signature"],
            },
            headers=self.donor_headers,
        )
        self.assertEqual(pending_verify.status_code, 202)
        self.assertEqual(pending_verify.json()["status"], "pending")

        # Settle o1 and sync
        self.client.post(
            "/api/v2/payments/sandbox/simulate",
            json={"order_id": o1["order_id"], "outcome": "captured"},
            headers=self.donor_headers,
        )
        sync_res = self.client.post(f"/api/v2/payments/{o1['payment_id']}/sync", headers=self.donor_headers)
        self.assertEqual(sync_res.status_code, 201)
        self.assertTrue(sync_res.json()["goal_reached"])

        # Now o2 settles later -> blocked cleanly because campaign reached its goal!
        sim2 = self.client.post(
            "/api/v2/payments/sandbox/simulate",
            json={"order_id": o2["order_id"], "outcome": "captured"},
            headers=self.creator_headers,
        ).json()
        overfund_res = self.client.post(
            "/api/v2/payments/verify",
            json={
                "razorpay_order_id": o2["order_id"],
                "razorpay_payment_id": sim2["razorpay_payment_id"],
                "razorpay_signature": sim2["razorpay_signature"],
            },
            headers=self.creator_headers,
        )
        self.assertEqual(overfund_res.status_code, 400)
        self.assertIn("goal", overfund_res.json()["error"].lower())

        # Cancel & Failure redaction tests on open campaign
        oc = self.client.post(
            "/api/v2/payments/create-order",
            json={"campaign_id": self.approved_camp_id, "amount": 250, "payment_method": "wallet"},
            headers=self.donor_headers,
        ).json()
        cancel_res = self.client.post(
            "/api/v2/payments/cancel",
            json={"order_id": oc["order_id"]},
            headers=self.donor_headers,
        )
        self.assertEqual(cancel_res.status_code, 200)
        self.assertEqual(cancel_res.json()["status"], "cancelled")

        ofail = self.client.post(
            "/api/v2/payments/create-order",
            json={"campaign_id": self.approved_camp_id, "amount": 250, "payment_method": "card"},
            headers=self.donor_headers,
        ).json()
        fail_res = self.client.post(
            "/api/v2/payments/failure",
            json={"order_id": ofail["order_id"], "description": "Bank refused ref 123456789012"},
            headers=self.donor_headers,
        )
        self.assertEqual(fail_res.status_code, 200)
        self.assertEqual(fail_res.json()["status"], "failed")
        self.assertIn("[REDACTED]", fail_res.json()["failure_reason"])

    def test_legacy_usd_campaign_credit_and_refund_conversion_preserved(self):
        # 8500 INR -> converts explicitly to 100.00 USD without mutating campaign currency='USD'
        order = self.client.post(
            "/api/v2/payments/create-order",
            json={"campaign_id": self.usd_camp_id, "amount": 8500, "payment_method": "upi"},
            headers=self.donor_headers,
        ).json()
        sim = self.client.post(
            "/api/v2/payments/sandbox/simulate",
            json={"order_id": order["order_id"], "outcome": "captured"},
            headers=self.donor_headers,
        ).json()
        verify_res = self.client.post(
            f"/api/v2/campaigns/{self.usd_camp_id}/donate",
            json={
                "razorpay_order_id": order["order_id"],
                "razorpay_payment_id": sim["razorpay_payment_id"],
                "razorpay_signature": sim["razorpay_signature"],
            },
            headers=self.donor_headers,
        )
        self.assertEqual(verify_res.status_code, 201)
        self.assertEqual(verify_res.json()["campaign_currency"], "USD")
        self.assertEqual(verify_res.json()["campaign_current_amount"], 100.0)
        self.assertTrue(verify_res.json()["goal_reached"])

        # Refund deducts converted 100.00 USD back down cleanly
        ref_res = self.client.post(
            f"/api/v2/admin/payments/{order['payment_id']}/refund",
            headers=self.admin_headers,
        )
        self.assertEqual(ref_res.status_code, 200)
        self.assertEqual(ref_res.json()["deducted_amount"], 100.0)

    def test_webhooks_verify_signature_handle_capture_dispute_and_deduplicate(self):
        # Missing signature -> 401
        self.assertEqual(
            self.client.post("/api/v2/payments/webhook", json={"event": "payment.captured"}).status_code,
            401,
        )

        # Create order to settle via Razorpay webhook event
        order = self.client.post(
            "/api/v2/payments/create-order",
            json={"campaign_id": self.approved_camp_id, "amount": 750, "payment_method": "upi"},
            headers=self.donor_headers,
        ).json()
        sim = self.client.post(
            "/api/v2/payments/sandbox/simulate",
            json={"order_id": order["order_id"], "outcome": "captured"},
            headers=self.donor_headers,
        ).json()

        cap_payload = {
            "event_id": "evt_capture_phase7_1",
            "event": "payment.captured",
            "payload": {
                "payment": {
                    "entity": {
                        "id": sim["razorpay_payment_id"],
                        "order_id": order["order_id"],
                        "amount": 75000,
                        "currency": "INR",
                        "method": "upi",
                        "notes": {"user_id": str(self.donor_id)},
                    }
                }
            },
        }
        raw_cap = json.dumps(cap_payload).encode("utf-8")
        cap_sig = hmac.new(Config.RAZORPAY_WEBHOOK_SECRET.encode("utf-8"), raw_cap, hashlib.sha256).hexdigest()

        wh_ok = self.client.post(
            "/api/v2/payments/webhook",
            content=raw_cap,
            headers={"X-Razorpay-Signature": cap_sig, "Content-Type": "application/json"},
        )
        self.assertEqual(wh_ok.status_code, 200)
        self.assertTrue(wh_ok.json()["verified"])
        donation_id = wh_ok.json()["payment_result"]["donation_id"]

        # Duplicate webhook event_id is ignored cleanly
        wh_dup = self.client.post(
            "/api/v2/payments/webhook",
            content=raw_cap,
            headers={"X-Razorpay-Signature": cap_sig, "Content-Type": "application/json"},
        )
        self.assertEqual(wh_dup.status_code, 200)
        self.assertTrue(wh_dup.json()["duplicate"])

        # Verified dispute webhook flags donation High risk without auto-banning user
        dispute_payload = {
            "event_id": "evt_dispute_phase7_1",
            "event": "payment.dispute.created",
            "payload": {
                "dispute": {"entity": {"payment_id": sim["razorpay_payment_id"]}},
            },
        }
        raw_disp = json.dumps(dispute_payload).encode("utf-8")
        disp_sig = hmac.new(Config.RAZORPAY_WEBHOOK_SECRET.encode("utf-8"), raw_disp, hashlib.sha256).hexdigest()

        disp_res = self.client.post(
            "/api/v2/payments/webhook",
            content=raw_disp,
            headers={"X-Razorpay-Signature": disp_sig, "Content-Type": "application/json"},
        )
        self.assertEqual(disp_res.status_code, 200)
        self.assertIn("VERIFIED_PAYMENT_DISPUTE", disp_res.json()["reason_codes"])

        with self.SessionLocal() as db:
            don = db.get(Donation, donation_id)
            self.assertTrue(don.is_suspicious)
            self.assertEqual(don.risk_level, "High")


if __name__ == "__main__":
    unittest.main()
