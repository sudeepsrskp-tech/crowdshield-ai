"""Tests for secure Campaign Delete & Archive feature across Flask v1 and FastAPI v2."""

from decimal import Decimal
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

from app import create_app
from config import Config
from fastapi_app.core.dependencies import (
    CurrentActor,
    create_actor_token,
    get_campaign_orm_service,
    get_campaign_service,
)
from fastapi_app.core.security import hash_password
from fastapi_app.db import (
    AuditLog,
    BlockchainRecord,
    Campaign,
    Donation,
    PaymentTransaction,
    User,
    create_engine_for_url,
    create_session_factory,
    get_db,
)
from fastapi_app.main import create_fastapi_app


class _FakeCursor:
    """In-memory transactional stand-in for PyMySQL DictCursor supporting rollback cleanly."""

    def __init__(self, state: dict):
        self._state = state
        self._working = None
        self._next_result = None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def execute(self, sql, args=()):
        q = " ".join(str(sql).split())
        if self._state.get("fail_on_delete") and q.startswith("DELETE FROM campaigns"):
            raise RuntimeError("Simulated MySQL lock timeout / failure")
        if self._state.get("fail_on_select"):
            raise RuntimeError("Simulated MySQL connection dropped")

        if q.startswith("SELECT * FROM campaigns WHERE id=%s"):
            cid = int(args[0])
            row = self._state["campaigns"].get(cid)
            self._next_result = dict(row) if row else None
        elif q.startswith("SELECT COUNT(*) AS cnt FROM donations WHERE campaign_id=%s AND tx_hash"):
            cid = int(args[0])
            cnt = sum(1 for d in self._state["donations"] if d["campaign_id"] == cid and (d.get("tx_hash") or "").strip())
            self._next_result = {"cnt": cnt}
        elif q.startswith("SELECT COUNT(*) AS cnt FROM donations WHERE campaign_id=%s"):
            cid = int(args[0])
            cnt = sum(1 for d in self._state["donations"] if d["campaign_id"] == cid)
            self._next_result = {"cnt": cnt}
        elif q.startswith("SELECT COUNT(*) AS cnt FROM payment_transactions WHERE campaign_id=%s"):
            cid = int(args[0])
            cnt = sum(1 for p in self._state["payments"] if p["campaign_id"] == cid)
            self._next_result = {"cnt": cnt}
        elif q.startswith("SELECT COUNT(*) AS cnt FROM blockchain_records WHERE campaign_id=%s"):
            cid = int(args[0])
            cnt = sum(1 for b in self._state["blockchain_records"] if b["campaign_id"] == cid)
            self._next_result = {"cnt": cnt}
        elif q.startswith("UPDATE campaigns SET is_active=0 WHERE id=%s"):
            cid = int(args[0])
            if cid in self._state["campaigns"]:
                self._state["campaigns"][cid]["is_active"] = 0
        elif q.startswith("INSERT INTO audit_logs"):
            self._state["audit_logs"].append({"actor_id": args[0], "actor_role": args[1], "entity_id": args[2], "details": args[3], "sql": q})
        elif q.startswith("INSERT INTO notifications"):
            self._state["notifications"].append({"user_id": args[0], "title": args[1], "message": args[2]})
        elif q.startswith("DELETE FROM campaigns WHERE id=%s"):
            cid = int(args[0])
            self._state["campaigns"].pop(cid, None)
        else:
            self._next_result = None

    def fetchone(self):
        return self._next_result


class _FakeConn:
    def __init__(self, state: dict):
        self.state = state
        self._snapshot = {
            "campaigns": {k: dict(v) for k, v in state["campaigns"].items()},
            "donations": [dict(d) for d in state["donations"]],
            "payments": [dict(p) for p in state["payments"]],
            "blockchain_records": [dict(b) for b in state["blockchain_records"]],
            "audit_logs": [dict(a) for a in state["audit_logs"]],
            "notifications": [dict(n) for n in state["notifications"]],
        }
        self.committed = False
        self.rolled_back = False
        self.closed = False

    def cursor(self):
        return _FakeCursor(self.state)

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True
        self.state["campaigns"] = self._snapshot["campaigns"]
        self.state["donations"] = self._snapshot["donations"]
        self.state["payments"] = self._snapshot["payments"]
        self.state["blockchain_records"] = self._snapshot["blockchain_records"]
        self.state["audit_logs"] = self._snapshot["audit_logs"]
        self.state["notifications"] = self._snapshot["notifications"]

    def close(self):
        self.closed = True


class FlaskCampaignDeleteTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app()
        self.app.config["TESTING"] = True
        self.client = self.app.test_client()
        self.db_state = {
            "campaigns": {
                10: {"id": 10, "title": "Pending Borewell", "creator_id": 2, "status": "pending", "is_active": 1},
                11: {"id": 11, "title": "Approved Empty Kit", "creator_id": 2, "status": "approved", "is_active": 1},
                12: {"id": 12, "title": "Funded Clinic", "creator_id": 2, "status": "approved", "is_active": 1},
                13: {"id": 13, "title": "On-Chain Relief", "creator_id": 2, "status": "approved", "is_active": 1},
                14: {"id": 14, "title": "Pending Payment Campaign", "creator_id": 2, "status": "approved", "is_active": 1},
            },
            "donations": [
                {"id": 101, "campaign_id": 12, "tx_hash": ""},
                {"id": 102, "campaign_id": 13, "tx_hash": "0x" + "a" * 64},
            ],
            "payments": [
                {"id": 201, "campaign_id": 14, "status": "pending"},
            ],
            "blockchain_records": [
                {"id": 301, "campaign_id": 13, "tx_hash": "0x" + "a" * 64},
            ],
            "audit_logs": [],
            "notifications": [],
        }

    def _login_session(self, user_id: int, is_admin: bool = False):
        with self.client.session_transaction() as sess:
            sess["user_id"] = user_id
            sess["is_admin"] = is_admin

    def test_1_owner_deletes_eligible_campaigns_and_writes_audit_log(self):
        self._login_session(user_id=2, is_admin=False)
        with patch("routes.campaigns.get_db", side_effect=lambda: _FakeConn(self.db_state)):
            res_pending = self.client.delete("/api/campaigns/10")
            res_approved_empty = self.client.delete("/api/campaigns/11")

        self.assertEqual(res_pending.status_code, 200)
        self.assertEqual(res_pending.get_json()["action"], "deleted")
        self.assertNotIn(10, self.db_state["campaigns"])

        self.assertEqual(res_approved_empty.status_code, 200)
        self.assertEqual(res_approved_empty.get_json()["action"], "deleted")
        self.assertNotIn(11, self.db_state["campaigns"])
        self.assertEqual(len(self.db_state["audit_logs"]), 2)

    def test_2_other_user_cannot_delete_campaign_and_csrf_origin_blocked(self):
        self._login_session(user_id=99, is_admin=False)
        with patch("routes.campaigns.get_db", side_effect=lambda: _FakeConn(self.db_state)):
            res = self.client.delete("/api/campaigns/10")
            self.assertEqual(res.status_code, 403)
            self.assertIn(10, self.db_state["campaigns"])

            # Cross-origin DELETE attempt is blocked cleanly by CSRF Origin guard
            self.login_csrf = self.client.delete(
                "/api/campaigns/10",
                headers={"Origin": "https://evil-csrf.example"},
            )
            self.assertEqual(self.login_csrf.status_code, 403)

    def test_3_unauthenticated_user_cannot_delete_campaign(self):
        res = self.client.delete("/api/campaigns/10")
        self.assertEqual(res.status_code, 401)
        self.assertIn(10, self.db_state["campaigns"])

    def test_4_missing_or_invalid_campaign_id_handled_cleanly(self):
        self._login_session(user_id=2, is_admin=False)
        self.assertEqual(self.client.delete("/api/campaigns/0").status_code, 400)
        self.assertEqual(self.client.delete("/api/campaigns/-5").status_code, 400)
        self.assertEqual(self.client.delete("/api/campaigns/abc").status_code, 400)

        with patch("routes.campaigns.get_db", side_effect=lambda: _FakeConn(self.db_state)):
            not_found = self.client.delete("/api/campaigns/999")
        self.assertEqual(not_found.status_code, 404)

    def test_5_campaign_with_donations_or_payments_blocks_hard_delete_and_archives_preserving_history(self):
        self._login_session(user_id=2, is_admin=False)
        with patch("routes.campaigns.get_db", side_effect=lambda: _FakeConn(self.db_state)):
            # Permanent delete blocked when donations exist
            blocked_don = self.client.delete("/api/campaigns/12")
            self.assertEqual(blocked_don.status_code, 409)
            self.assertTrue(blocked_don.get_json()["can_archive"])
            self.assertIn(12, self.db_state["campaigns"])

            # Permanent delete ALSO blocked when only payment_transactions exist
            blocked_pay = self.client.delete("/api/campaigns/14")
            self.assertEqual(blocked_pay.status_code, 409)
            self.assertEqual(blocked_pay.get_json()["payment_count"], 1)

            # Archive mode deactivates campaign while preserving donations
            archived = self.client.delete("/api/campaigns/12?mode=archive")
            self.assertEqual(archived.status_code, 200)
            body = archived.get_json()
            self.assertEqual(body["action"], "archived")
            self.assertFalse(body["is_active"])
            self.assertEqual(body["preserved_donations"], 1)
            self.assertEqual(self.db_state["campaigns"][12]["is_active"], 0)
            self.assertEqual(len([d for d in self.db_state["donations"] if d["campaign_id"] == 12]), 1)

            # Duplicate archive request succeeds idempotently
            dup_archived = self.client.delete("/api/campaigns/12?mode=archive")
            self.assertEqual(dup_archived.status_code, 200)

    def test_6_campaign_with_blockchain_transactions_preserves_references_via_archive(self):
        self._login_session(user_id=2, is_admin=False)
        with patch("routes.campaigns.get_db", side_effect=lambda: _FakeConn(self.db_state)):
            blocked = self.client.delete("/api/campaigns/13")
            self.assertEqual(blocked.status_code, 409)
            self.assertGreaterEqual(blocked.get_json()["blockchain_count"], 1)

            archived = self.client.delete("/api/campaigns/13?mode=archive")
            self.assertEqual(archived.status_code, 200)
            self.assertGreaterEqual(archived.get_json()["preserved_blockchain_records"], 1)
            self.assertEqual(len(self.db_state["blockchain_records"]), 1)
            self.assertEqual(len([d for d in self.db_state["donations"] if d["campaign_id"] == 13]), 1)

    def test_7_admin_deletes_empty_and_archives_funded_campaign_with_owner_notification(self):
        self._login_session(user_id=1, is_admin=True)
        with patch("routes.campaigns.get_db", side_effect=lambda: _FakeConn(self.db_state)):
            del_res = self.client.delete("/api/campaigns/10")
            self.assertEqual(del_res.status_code, 200)
            self.assertEqual(del_res.get_json()["action"], "deleted")

            arch_res = self.client.delete("/api/campaigns/12?mode=archive")
            self.assertEqual(arch_res.status_code, 200)
            self.assertEqual(arch_res.get_json()["action"], "archived")
            self.assertEqual(len(self.db_state["notifications"]), 2)

    def test_8_database_failure_rolls_back_transaction_and_returns_safe_500(self):
        self._login_session(user_id=2, is_admin=False)
        self.db_state["fail_on_delete"] = True
        conns = []

        def _make_conn():
            c = _FakeConn(self.db_state)
            conns.append(c)
            return c

        with patch("routes.campaigns.get_db", side_effect=_make_conn):
            res = self.client.delete("/api/campaigns/10")

        self.assertEqual(res.status_code, 500)
        body = res.get_json()
        self.assertNotIn("mysql", body["error"].lower())
        self.assertNotIn("runtimeerror", body["error"].lower())
        self.assertTrue(conns[0].rolled_back)
        self.assertTrue(conns[0].closed)
        # Campaign & audit log rolled back cleanly!
        self.assertIn(10, self.db_state["campaigns"])
        self.assertEqual(len(self.db_state["audit_logs"]), 0)


class FastAPIV2CampaignDeleteTests(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "v2_delete.db"
        self.db_url = f"sqlite:///{self.db_path.as_posix()}"
        self._env_patch = patch.dict(
            os.environ,
            {
                "JWT_SECRET_KEY": "synthetic-delete-v2-jwt-secret-32bytes!",
                "SECRET_KEY": "synthetic-delete-v2-app-secret-32bytes!!",
                "DATABASE_URL": self.db_url,
            },
            clear=False,
        )
        self._env_patch.start()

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
            finally:
                db.close()

        self.app.dependency_overrides[get_db] = _override_get_db
        self.app.dependency_overrides[get_campaign_service] = get_campaign_orm_service
        self.client = TestClient(self.app)

        with self.SessionLocal() as db:
            owner = User(
                username="owner_del",
                email="owner_del@example.com",
                password_hash=hash_password("Owner@123"),
                is_admin=False,
                profile_complete=True,
                token_version=1,
            )
            db.add(owner)
            db.flush()

            camp_tx = Campaign(
                title="Chain Backed Aid",
                description="Approved campaign with on-chain link",
                goal_amount=Decimal("20000.00"),
                current_amount=Decimal("1000.00"),
                currency="INR",
                creator_id=owner.id,
                status="approved",
                is_active=True,
            )
            camp_pay = Campaign(
                title="Payment Attempt Aid",
                description="Approved campaign with failed payment order",
                goal_amount=Decimal("20000.00"),
                current_amount=Decimal("0.00"),
                currency="INR",
                creator_id=owner.id,
                status="approved",
                is_active=True,
            )
            db.add_all([camp_tx, camp_pay])
            db.flush()

            db.add(
                BlockchainRecord(
                    campaign_id=camp_tx.id,
                    chain_id=11155111,
                    contract_address="0x1111111111111111111111111111111111111111",
                    tx_hash="0x" + "d" * 64,
                )
            )
            db.add(
                PaymentTransaction(
                    user_id=owner.id,
                    campaign_id=camp_pay.id,
                    provider="sandbox",
                    payment_method="upi",
                    amount=Decimal("500.00"),
                    amount_paise=50000,
                    currency="INR",
                    receipt="rcpt_del_1",
                    status="failed",
                )
            )
            db.commit()
            self.owner_id = owner.id
            self.camp_tx_id = camp_tx.id
            self.camp_pay_id = camp_pay.id

        self.owner_headers = {
            "Authorization": f"Bearer {create_actor_token(CurrentActor(user_id=self.owner_id, username='owner_del', is_admin=False, profile_complete=True))}"
        }

    def tearDown(self):
        self.app.dependency_overrides.clear()
        self.engine.dispose()
        self._tmpdir.cleanup()
        self._env_patch.stop()

    def test_v2_blocks_hard_delete_on_payment_or_blockchain_history_and_allows_archive(self):
        # Hard delete blocked when only payment_transactions exists
        self.assertEqual(
            self.client.delete(f"/api/v2/campaigns/{self.camp_pay_id}", headers=self.owner_headers).status_code,
            400,
        )
        # Hard delete blocked when blockchain_records exists
        self.assertEqual(
            self.client.delete(f"/api/v2/campaigns/{self.camp_tx_id}", headers=self.owner_headers).status_code,
            400,
        )
        # ?mode=archive safely deactivates while preserving blockchain record & creating audit log
        arch = self.client.delete(
            f"/api/v2/campaigns/{self.camp_tx_id}?mode=archive",
            headers=self.owner_headers,
        )
        self.assertEqual(arch.status_code, 200)
        self.assertEqual(arch.json()["action"], "archived")
        self.assertEqual(arch.json()["preserved_blockchain_records"], 1)

        with self.SessionLocal() as db:
            self.assertFalse(db.get(Campaign, self.camp_tx_id).is_active)
            self.assertEqual(db.query(BlockchainRecord).filter(BlockchainRecord.campaign_id == self.camp_tx_id).count(), 1)
            self.assertEqual(db.query(AuditLog).filter(AuditLog.action == "CAMPAIGN_ARCHIVED").count(), 1)


class AdminArchivePermanentDeleteAndAnonymizeTests(unittest.TestCase):
    """Covers Requirements 2-5 across Flask & FastAPI v2: Archive, Archived UI APIs, Exact-Title Delete & Anonymization."""

    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "v2_admin_archive.db"
        self.db_url = f"sqlite:///{self.db_path.as_posix()}"
        self.storage_dir = Path(self._tmpdir.name) / "private_uploads"

        self._env_patch = patch.dict(
            os.environ,
            {
                "JWT_SECRET_KEY": "synthetic-archive-jwt-test-secret-32b!",
                "SECRET_KEY": "synthetic-archive-app-secret-key-32bytes!",
                "DATABASE_URL": self.db_url,
            },
            clear=False,
        )
        self._env_patch.start()
        self._orig_upload_dir = Config.PRIVATE_UPLOAD_DIR
        Config.PRIVATE_UPLOAD_DIR = str(self.storage_dir)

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
        self.app.dependency_overrides[get_campaign_service] = get_campaign_orm_service
        self.client = TestClient(self.app)

        from fastapi_app.db.models import (
            Document,
            DocumentChunk,
            DocumentFinding,
            Donation,
            FraudRiskEvent,
            Investigation,
        )
        from fastapi_app.documents.storage import PrivateStorage

        storage = PrivateStorage(self.storage_dir)

        with self.SessionLocal() as db:
            admin = User(
                username="arch_admin",
                email="arch_admin@example.com",
                password_hash=hash_password("Admin@123"),
                is_admin=True,
                profile_complete=True,
                token_version=1,
            )
            creator = User(
                username="arch_creator",
                email="arch_creator@example.com",
                password_hash=hash_password("Creator@123"),
                is_admin=False,
                profile_complete=True,
                token_version=1,
            )
            db.add_all([admin, creator])
            db.flush()

            camp_empty = Campaign(
                title="Empty Cleanout Campaign",
                description="Eligible for permanent removal only after archiving.",
                goal_amount=Decimal("10000.00"),
                current_amount=Decimal("0.00"),
                currency="INR",
                creator_id=creator.id,
                status="approved",
                is_active=True,
            )
            camp_sibling = Campaign(
                title="Sibling Untouched Campaign",
                description="Active sibling campaign that must remain unaffected.",
                goal_amount=Decimal("12000.00"),
                current_amount=Decimal("0.00"),
                currency="INR",
                creator_id=creator.id,
                status="approved",
                is_active=True,
            )
            camp_refund_dispute = Campaign(
                title="Protected Financial & Dispute Campaign",
                description="Story with personal contact detail for anonymization check.",
                goal_amount=Decimal("25000.00"),
                current_amount=Decimal("1000.00"),
                currency="INR",
                creator_id=creator.id,
                status="approved",
                is_active=True,
            )
            db.add_all([camp_empty, camp_sibling, camp_refund_dispute])
            db.flush()

            storage_key = storage.save_bytes(camp_empty.id, ".pdf", b"%PDF-1.4\n%test\n")
            doc_empty = Document(
                campaign_id=camp_empty.id,
                uploaded_by=creator.id,
                original_filename="empty_quote.pdf",
                storage_key=storage_key,
                mime_type="application/pdf",
                file_size_bytes=16,
                sha256_hash="1" * 64,
                ocr_status="completed",
            )
            db.add(doc_empty)
            db.flush()
            db.add(
                DocumentFinding(
                    document_id=doc_empty.id,
                    campaign_id=camp_empty.id,
                    extracted_text="Vendor quote INR 5000",
                    extracted_amount=Decimal("5000.00"),
                    extracted_currency="INR",
                    issuer_name="Vendor X",
                    review_status="pending_review",
                )
            )
            db.add(
                DocumentChunk(
                    document_id=doc_empty.id,
                    campaign_id=camp_empty.id,
                    chunk_index=0,
                    chunk_text="Vendor quote INR 5000",
                    token_count=4,
                    embedding=[0.0] * 384,
                )
            )
            db.add(
                Investigation(
                    campaign_id=camp_empty.id,
                    requested_by=admin.id,
                    status="completed",
                    human_decision="rejected",
                    summary="Empty campaign archived cleanup test",
                )
            )
            db.add(
                Investigation(
                    campaign_id=camp_sibling.id,
                    requested_by=admin.id,
                    status="completed",
                    human_decision="approved",
                    summary="Sibling investigation must stay",
                )
            )

            # Financial + refund + dispute + blockchain on protected campaign
            db.add(
                Donation(
                    amount=Decimal("1000.00"),
                    currency="INR",
                    campaign_id=camp_refund_dispute.id,
                    donor_id=creator.id,
                    payment_method="upi",
                    payment_status="refunded",
                    tx_hash="0x" + "e" * 64,
                )
            )
            db.add(
                FraudRiskEvent(
                    entity_type="campaign",
                    entity_id=camp_refund_dispute.id,
                    user_id=creator.id,
                    event_type="payment_dispute",
                    risk_level="High",
                    reason_codes='["PAYMENT_DISPUTE"]',
                    review_status="pending_review",
                )
            )
            doc_prot = Document(
                campaign_id=camp_refund_dispute.id,
                uploaded_by=creator.id,
                original_filename="protected_invoice.pdf",
                storage_key=storage.save_bytes(camp_refund_dispute.id, ".pdf", b"%PDF-1.4\n"),
                mime_type="application/pdf",
                file_size_bytes=10,
                sha256_hash="2" * 64,
                ocr_status="completed",
            )
            db.add(doc_prot)
            db.flush()
            db.add(
                DocumentFinding(
                    document_id=doc_prot.id,
                    campaign_id=camp_refund_dispute.id,
                    extracted_text="Medical invoice INR 1000",
                    extracted_amount=Decimal("1000.00"),
                    extracted_currency="INR",
                    issuer_name="Ravi Personal Clinic",
                    review_status="confirmed_match",
                )
            )
            db.commit()

            self.admin_id = admin.id
            self.creator_id = creator.id
            self.camp_empty_id = camp_empty.id
            self.camp_sibling_id = camp_sibling.id
            self.camp_prot_id = camp_refund_dispute.id
            self.empty_storage_key = storage_key
            self.sibling_inv_title = "Sibling Untouched Campaign"

        self.admin_headers = {
            "Authorization": f"Bearer {create_actor_token(CurrentActor(user_id=self.admin_id, username='arch_admin', is_admin=True, profile_complete=True))}"
        }
        self.user_headers = {
            "Authorization": f"Bearer {create_actor_token(CurrentActor(user_id=self.creator_id, username='arch_creator', is_admin=False, profile_complete=True))}"
        }

    def tearDown(self):
        self.app.dependency_overrides.clear()
        self.engine.dispose()
        Config.PRIVATE_UPLOAD_DIR = self._orig_upload_dir
        self._tmpdir.cleanup()
        self._env_patch.stop()

    def test_admin_rbac_archive_public_hiding_exact_title_delete_and_safe_anonymize(self):
        # 5. Non-admin / unauthenticated rejected on all admin archive/delete/anonymize routes
        self.assertEqual(self.client.get("/api/v2/admin/campaigns/archived").status_code, 401)
        self.assertEqual(
            self.client.post(f"/api/v2/admin/campaigns/{self.camp_empty_id}/archive", headers=self.user_headers).status_code,
            403,
        )
        self.assertEqual(
            self.client.request(
                "DELETE",
                f"/api/v2/admin/campaigns/{self.camp_empty_id}/permanent-delete",
                json={"confirm_title": "Empty Cleanout Campaign"},
                headers=self.user_headers,
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                f"/api/v2/admin/campaigns/{self.camp_prot_id}/anonymize",
                json={"confirm_title": "Protected Financial & Dispute Campaign"},
                headers=self.user_headers,
            ).status_code,
            403,
        )

        # 1. Active campaign CANNOT be permanently deleted even by admin with exact title
        active_del = self.client.request(
            "DELETE",
            f"/api/v2/admin/campaigns/{self.camp_empty_id}/permanent-delete",
            json={"confirm_title": "Empty Cleanout Campaign"},
            headers=self.admin_headers,
        )
        self.assertEqual(active_del.status_code, 409)
        self.assertEqual(active_del.json()["code"], "active_campaign_cannot_be_deleted")

        # 2 & 3 & 4. Admin archives empty campaign -> leaves public browse, enters admin archive, preserves ID & subtree
        arch_empty = self.client.post(
            f"/api/v2/admin/campaigns/{self.camp_empty_id}/archive",
            headers=self.admin_headers,
        )
        self.assertEqual(arch_empty.status_code, 200)
        self.assertFalse(arch_empty.json()["is_active"])
        self.assertIsNotNone(arch_empty.json()["archived_at"])

        public_ids = [c["id"] for c in self.client.get("/api/v2/campaigns").json()["items"]]
        self.assertNotIn(self.camp_empty_id, public_ids)
        self.assertIn(self.camp_sibling_id, public_ids)

        archived_list = self.client.get("/api/v2/admin/campaigns/archived", headers=self.admin_headers).json()["items"]
        self.assertEqual([c["id"] for c in archived_list], [self.camp_empty_id])
        self.assertTrue(archived_list[0]["can_permanent_delete"])

        # Archived campaigns reject new donation orders
        order_attempt = self.client.post(
            "/api/v2/payments/create-order",
            json={"campaign_id": self.camp_empty_id, "amount": 500, "payment_method": "upi"},
            headers=self.user_headers,
        )
        self.assertEqual(order_attempt.status_code, 400)
        self.assertIn("not currently accepting donations", order_attempt.json()["error"])

        # 6. Wrong exact-title confirmation fails; exact match permanently deletes eligible archived campaign + files
        bad_title = self.client.request(
            "DELETE",
            f"/api/v2/admin/campaigns/{self.camp_empty_id}/permanent-delete",
            json={"confirm_title": "Empty Cleanout"},
            headers=self.admin_headers,
        )
        self.assertEqual(bad_title.status_code, 400)
        self.assertEqual(bad_title.json()["code"], "title_confirmation_mismatch")

        ok_del = self.client.request(
            "DELETE",
            f"/api/v2/admin/campaigns/{self.camp_empty_id}/permanent-delete",
            json={"confirm_title": "Empty Cleanout Campaign"},
            headers=self.admin_headers,
        )
        self.assertEqual(ok_del.status_code, 200)
        self.assertEqual(ok_del.json()["action"], "deleted")
        self.assertFalse((self.storage_dir / self.empty_storage_key).exists())

        # Sibling campaign, its investigation, and audit logs remain intact
        with self.SessionLocal() as db:
            from fastapi_app.db.models import Investigation
            self.assertIsNone(db.get(Campaign, self.camp_empty_id))
            self.assertIsNotNone(db.get(Campaign, self.camp_sibling_id))
            self.assertEqual(db.query(Investigation).filter(Investigation.campaign_id == self.camp_sibling_id).count(), 1)
            self.assertEqual(db.query(AuditLog).filter(AuditLog.action == "CAMPAIGN_PERMANENTLY_DELETED").count(), 1)

        # 7. Archive protected campaign (refund + dispute + blockchain) -> blocks permanent delete -> allows Anonymize
        self.assertEqual(
            self.client.post(f"/api/v2/admin/campaigns/{self.camp_prot_id}/archive", headers=self.admin_headers).status_code,
            200,
        )
        blocked_prot = self.client.request(
            "DELETE",
            f"/api/v2/admin/campaigns/{self.camp_prot_id}/permanent-delete",
            json={"confirm_title": "Protected Financial & Dispute Campaign"},
            headers=self.admin_headers,
        )
        self.assertEqual(blocked_prot.status_code, 409)
        prot_body = blocked_prot.json()
        self.assertEqual(prot_body["code"], "protected_records_exist")
        self.assertTrue(prot_body["can_anonymize"])
        self.assertEqual(prot_body["preserved_donations"], 1)
        self.assertEqual(prot_body["preserved_refunds"], 1)
        self.assertEqual(prot_body["preserved_disputes"], 1)
        self.assertEqual(prot_body["preserved_blockchain_records"], 1)

        # Anonymize personal data retains donations, refunds, disputes, blockchain, while scrubbing PII
        anon = self.client.post(
            f"/api/v2/admin/campaigns/{self.camp_prot_id}/anonymize",
            json={"confirm_title": "Protected Financial & Dispute Campaign"},
            headers=self.admin_headers,
        )
        self.assertEqual(anon.status_code, 200)
        self.assertEqual(anon.json()["action"], "anonymized")
        self.assertEqual(anon.json()["preserved_donations"], 1)
        self.assertEqual(anon.json()["preserved_blockchain_records"], 1)

        archived_after = self.client.get("/api/v2/admin/campaigns/archived", headers=self.admin_headers).json()["items"]
        self.assertEqual(len(archived_after), 1)
        self.assertEqual(archived_after[0]["creator_username"], "Creator anonymized")
        self.assertIn("(Anonymized)", archived_after[0]["title"])
        self.assertIsNotNone(archived_after[0]["anonymized_at"])

        with self.SessionLocal() as db:
            from fastapi_app.db.models import DocumentFinding, Donation, FraudRiskEvent
            self.assertEqual(db.query(Donation).filter(Donation.campaign_id == self.camp_prot_id).count(), 1)
            self.assertEqual(
                db.query(FraudRiskEvent)
                .filter(FraudRiskEvent.entity_id == self.camp_prot_id, FraudRiskEvent.event_type == "payment_dispute")
                .count(),
                1,
            )
            finding = db.query(DocumentFinding).first()
            self.assertEqual(finding.issuer_name, "Anonymized")
            self.assertEqual(db.query(AuditLog).filter(AuditLog.action == "CAMPAIGN_ANONYMIZED").count(), 1)


class _FlaskAdminFakeCursor(_FakeCursor):
    def execute(self, sql, args=()):
        q = " ".join(str(sql).split())
        if q.startswith("SELECT COUNT(*) AS cnt FROM donations WHERE campaign_id=%s AND COALESCE(payment_status,'paid')='refunded'"):
            cid = int(args[0])
            cnt = sum(1 for d in self._state["donations"] if d["campaign_id"] == cid and d.get("payment_status") == "refunded")
            self._next_result = {"cnt": cnt}
            return
        if q.startswith("SELECT COUNT(*) AS cnt FROM payment_transactions WHERE campaign_id=%s AND status='refunded'"):
            cid = int(args[0])
            cnt = sum(1 for p in self._state["payments"] if p["campaign_id"] == cid and p.get("status") == "refunded")
            self._next_result = {"cnt": cnt}
            return
        if q.startswith("SELECT COUNT(*) AS cnt FROM fraud_risk_events"):
            cid = int(args[0])
            cnt = sum(
                1 for ev in self._state.get("risk_events", [])
                if ev.get("event_type") == "payment_dispute" and ev.get("entity_id") == cid
            )
            self._next_result = {"cnt": cnt}
            return
        if q.startswith("UPDATE campaigns SET is_active=0, archived_at="):
            now_dt, cid = args[0], int(args[1])
            if cid in self._state["campaigns"]:
                self._state["campaigns"][cid]["is_active"] = 0
                if not self._state["campaigns"][cid].get("archived_at"):
                    self._state["campaigns"][cid]["archived_at"] = now_dt
            return
        if q.startswith("DELETE FROM fraud_risk_events"):
            cid = int(args[0])
            self._state["risk_events"] = [
                ev for ev in self._state.get("risk_events", [])
                if not (ev.get("entity_id") == cid and ev.get("event_type") != "payment_dispute")
            ]
            self.rowcount = 0
            return
        if q.startswith("UPDATE campaigns SET title=%s, description=%s"):
            anon_title, anon_desc, now_dt, cid = args[0], args[1], args[2], int(args[3])
            if cid in self._state["campaigns"]:
                self._state["campaigns"][cid].update({
                    "title": anon_title,
                    "description": anon_desc,
                    "transparency_plan_json": None,
                    "anonymized_at": now_dt,
                })
            return
        super().execute(sql, args)


class _FlaskAdminFakeConn(_FakeConn):
    def __init__(self, state: dict):
        super().__init__(state)
        self._snapshot["risk_events"] = [dict(r) for r in state.get("risk_events", [])]

    def cursor(self):
        return _FlaskAdminFakeCursor(self.state)

    def rollback(self):
        self.state["risk_events"] = [dict(r) for r in self._snapshot["risk_events"]]
        super().rollback()


class FlaskAdminArchiveAndDeleteTests(unittest.TestCase):
    """Verify Flask v1 /api/admin/campaigns archive, archived list, exact-title permanent delete & anonymize."""

    def setUp(self):
        self.app = create_app()
        self.app.config["TESTING"] = True
        self.client = self.app.test_client()
        self.db_state = {
            "campaigns": {
                101: {
                    "id": 101,
                    "title": "Flask Empty Target",
                    "description": "Empty campaign for Flask archive and delete test.",
                    "creator_id": 2,
                    "creator_name": "creator_flask",
                    "goal_amount": 5000.0,
                    "current_amount": 0.0,
                    "currency": "INR",
                    "status": "approved",
                    "is_active": 1,
                    "archived_at": None,
                    "anonymized_at": None,
                },
                102: {
                    "id": 102,
                    "title": "Flask Protected Dispute",
                    "description": "Campaign with dispute/refund history.",
                    "creator_id": 2,
                    "creator_name": "creator_flask",
                    "goal_amount": 10000.0,
                    "current_amount": 500.0,
                    "currency": "INR",
                    "status": "approved",
                    "is_active": 1,
                    "archived_at": None,
                    "anonymized_at": None,
                },
            },
            "donations": [
                {"id": 1, "campaign_id": 102, "payment_status": "refunded", "tx_hash": ""},
            ],
            "payments": [],
            "blockchain_records": [],
            "risk_events": [
                {"id": 1, "entity_type": "campaign", "entity_id": 102, "event_type": "payment_dispute"},
            ],
            "audit_logs": [],
            "notifications": [],
        }

    def _login_admin(self):
        with self.client.session_transaction() as sess:
            sess["user_id"] = 1
            sess["is_admin"] = True

    def _login_user(self):
        with self.client.session_transaction() as sess:
            sess["user_id"] = 2
            sess["is_admin"] = False

    def test_flask_admin_archive_permanent_delete_and_anonymize(self):
        # Non-admin blocked
        self._login_user()
        self.assertEqual(self.client.get("/api/admin/campaigns/archived").status_code, 403)
        self.assertEqual(self.client.post("/api/admin/campaigns/101/archive").status_code, 403)

        self._login_admin()
        with (
            patch("routes.admin.get_db", side_effect=lambda: _FlaskAdminFakeConn(self.db_state)),
            patch("routes.admin.v2_sync.count_v2_protected_references", return_value={
                "donation_count": 0, "payment_count": 0, "refund_count": 0, "dispute_count": 0, "blockchain_count": 0
            }),
            patch("routes.admin.v2_sync.sync_campaign_removed_in_v2", return_value=False),
            patch("routes.admin.v2_sync.anonymize_campaign_in_v2", return_value=False),
            patch("routes.admin.query_db", side_effect=lambda sql, params=(), one=False, commit=False: [
                dict(c) for c in self.db_state["campaigns"].values() if not bool(c["is_active"])
            ] if "WHERE c.is_active=FALSE" in str(sql) else []),
        ):
            # Active campaign cannot be permanently deleted
            act_del = self.client.delete(
                "/api/admin/campaigns/101/permanent-delete",
                json={"confirm_title": "Flask Empty Target"},
            )
            self.assertEqual(act_del.status_code, 409)
            self.assertEqual(act_del.get_json()["code"], "active_campaign_cannot_be_deleted")

            # Archive empty campaign
            arch = self.client.post("/api/admin/campaigns/101/archive")
            self.assertEqual(arch.status_code, 200)
            self.assertEqual(self.db_state["campaigns"][101]["is_active"], 0)

            # Archived endpoint shows archived campaign
            arch_list = self.client.get("/api/admin/campaigns/archived")
            self.assertEqual(arch_list.status_code, 200)
            self.assertEqual([c["id"] for c in arch_list.get_json()], [101])

            # Mismatched title rejected; exact title deletes permanently
            self.assertEqual(
                self.client.delete(
                    "/api/admin/campaigns/101/permanent-delete",
                    json={"confirm_title": "Wrong Title"},
                ).status_code,
                400,
            )
            ok_del = self.client.delete(
                "/api/admin/campaigns/101/permanent-delete",
                json={"confirm_title": "Flask Empty Target"},
            )
            self.assertEqual(ok_del.status_code, 200)
            self.assertNotIn(101, self.db_state["campaigns"])

            # Protected archived campaign blocks delete and allows anonymize
            self.assertEqual(self.client.post("/api/admin/campaigns/102/archive").status_code, 200)
            prot_del = self.client.delete(
                "/api/admin/campaigns/102/permanent-delete",
                json={"confirm_title": "Flask Protected Dispute"},
            )
            self.assertEqual(prot_del.status_code, 409)
            self.assertTrue(prot_del.get_json()["can_anonymize"])

            anon = self.client.post(
                "/api/admin/campaigns/102/anonymize",
                json={"confirm_title": "Flask Protected Dispute"},
            )
            self.assertEqual(anon.status_code, 200)
            self.assertEqual(anon.get_json()["action"], "anonymized")
            self.assertIn("(Anonymized)", self.db_state["campaigns"][102]["title"])
            self.assertEqual(len(self.db_state["donations"]), 1)
            self.assertEqual(len(self.db_state["risk_events"]), 1)

    def test_already_archived_legacy_campaign_without_archived_at_is_listed_and_protected(self):
        # Campaign ID 2 mirroring pre-existing archived "AI plantetion" (is_active=0, archived_at=None, 1 donation, 1 payment)
        self.db_state["campaigns"][2] = {
            "id": 2,
            "title": "AI plantetion",
            "description": "Legacy archived campaign",
            "creator_id": 2,
            "creator_name": "creator_flask",
            "goal_amount": 1000000.0,
            "current_amount": 500.0,
            "currency": "INR",
            "status": "approved",
            "is_active": 0,
            "archived_at": None,
            "anonymized_at": None,
        }
        self.db_state["donations"].append({"id": 2, "campaign_id": 2, "payment_status": "paid", "tx_hash": ""})
        self.db_state["payments"].append({"id": 2, "campaign_id": 2, "status": "paid"})

        self._login_admin()
        with (
            patch("routes.admin.get_db", side_effect=lambda: _FlaskAdminFakeConn(self.db_state)),
            patch("routes.admin.v2_sync.count_v2_protected_references", return_value={
                "donation_count": 0, "payment_count": 0, "refund_count": 0,
                "dispute_count": 0, "document_count": 1, "verified_document_count": 1, "blockchain_count": 0,
            }),
            patch("routes.admin.query_db", side_effect=lambda sql, params=(), one=False, commit=False: [
                dict(c) for c in self.db_state["campaigns"].values() if not bool(c["is_active"])
            ] if "WHERE c.is_active=FALSE" in str(sql) else []),
        ):
            res = self.client.get("/api/admin/campaigns/archived")
            self.assertEqual(res.status_code, 200)
            items = res.get_json()
            ids = [c["id"] for c in items]
            self.assertIn(2, ids)
            c2 = next(c for c in items if c["id"] == 2)
            self.assertTrue(c2["is_archived"])
            self.assertEqual(c2["document_count"], 1)

            # Attempting permanent deletion of protected legacy archived campaign blocks safely with clear reason
            blocked = self.client.delete(
                "/api/admin/campaigns/2/permanent-delete",
                json={"confirm_title": "AI plantetion"},
            )
            self.assertEqual(blocked.status_code, 409)
            body = blocked.get_json()
            self.assertEqual(body["code"], "protected_records_exist")
            self.assertIn("1 donation(s)", body["error"])
            self.assertIn("1 payment transaction(s)", body["error"])
            self.assertIn("1 verified supporting document finding(s)", body["error"])
            self.assertIn(2, self.db_state["campaigns"])


if __name__ == "__main__":
    unittest.main()
