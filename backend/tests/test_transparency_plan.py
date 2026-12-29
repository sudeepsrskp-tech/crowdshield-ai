"""Backend tests for Step 2 Transparency Plan validation, DB persistence & Alembic 0003."""

from datetime import datetime
from decimal import Decimal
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

import transparency as tp
import v2_sync
from app import create_app
from fastapi_app.core.dependencies import (
    CurrentActor,
    create_actor_token,
    get_campaign_orm_service,
    get_campaign_service,
)
from fastapi_app.core.security import hash_password
from fastapi_app.db import Campaign, User, create_engine_for_url, create_session_factory, get_db
from fastapi_app.main import create_fastapi_app


class TransparencyPlanBackendTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app()
        self.app.config["TESTING"] = True
        self.client = self.app.test_client()

    def test_validate_transparency_plan_handles_valid_duplicate_invalid_amount_and_dates(self):
        # Empty / None allowed cleanly (optional Step 2)
        self.assertEqual(tp.validate_transparency_plan(None, 50000), (None, None, None))
        self.assertEqual(tp.validate_transparency_plan({"allocations": [], "milestones": []}, 50000), (None, None, None))

        # Invalid negative/zero amount -> error
        _, _, err_amt = tp.validate_transparency_plan(
            {"allocations": [{"expense_name": "Solar Panels", "amount": 0}], "milestones": []},
            50000,
        )
        self.assertIn("₹1", err_amt)

        # Duplicate allocation name (case-insensitive) -> error
        _, _, err_dup = tp.validate_transparency_plan(
            {
                "allocations": [
                    {"expense_name": "Solar Panels", "amount": 20000},
                    {"expense_name": "solar panels", "amount": 10000},
                ],
                "milestones": [],
            },
            50000,
        )
        self.assertIn("duplicate", err_dup.lower())

        # Invalid milestone calendar date -> error
        _, _, err_date = tp.validate_transparency_plan(
            {"allocations": [], "milestones": [{"title": "Phase 1", "target_date": "2026-02-30"}]},
            50000,
        )
        self.assertIn("date", err_date.lower())

        # Valid allocations + out-of-order milestones -> normalized & sorted chronologically
        plan_dict, plan_json, err_ok = tp.validate_transparency_plan(
            {
                "allocations": [
                    {"expense_name": "Hardware", "amount": 35000},
                    {"expense_name": "Installation", "amount": 20000},
                ],
                "milestones": [
                    {"title": "Go Live", "target_date": "2027-02-15", "description": "Testing complete"},
                    {"title": "Purchase", "target_date": "2027-01-10", "description": ""},
                ],
            },
            50000,
        )
        self.assertIsNone(err_ok)
        self.assertIsNotNone(plan_json)
        self.assertEqual(plan_dict["total_allocated_inr"], 55000.0)
        self.assertTrue(plan_dict["exceeds_goal"])
        self.assertEqual([m["title"] for m in plan_dict["milestones"]], ["Purchase", "Go Live"])

    def test_flask_create_campaign_persists_transparency_plan_and_rejects_bad_plan(self):
        with self.client.session_transaction() as sess:
            sess["user_id"] = 2
            sess["is_admin"] = False

        # Reject invalid milestone date on POST /api/campaigns
        with patch("routes.campaigns.query_db", return_value={"profile_complete": 1, "is_admin": 0}):
            bad_res = self.client.post(
                "/api/campaigns",
                json={
                    "title": "Rural Water Grid",
                    "description": "Installing clean drinking water purification units.",
                    "goal_amount": 50000,
                    "transparency_plan": {
                        "allocations": [{"expense_name": "Pump", "amount": 25000}],
                        "milestones": [{"title": "Install", "target_date": "not-a-date"}],
                    },
                },
            )
        self.assertEqual(bad_res.status_code, 400)

        # Valid plan saves JSON in DB & returns normalized plan
        captured_calls = []

        def _mock_query(sql, args=(), one=False, commit=False):
            captured_calls.append((sql, args))
            if "FROM users" in sql:
                return {"profile_complete": 1, "is_admin": 0}
            return 77

        with patch("routes.campaigns.query_db", side_effect=_mock_query), patch(
            "routes.campaigns.fr.record_campaign_change_signal",
            return_value=(False, []),
        ):
            ok_res = self.client.post(
                "/api/campaigns",
                json={
                    "title": "Rural Water Grid",
                    "description": "Installing clean drinking water purification units.",
                    "goal_amount": 50000,
                    "transparency_plan": {
                        "allocations": [{"expense_name": "Pump", "amount": 50000}],
                        "milestones": [{"title": "Install", "target_date": "2027-01-20", "description": "Setup"}],
                    },
                },
            )
        self.assertEqual(ok_res.status_code, 201)
        body = ok_res.get_json()
        self.assertEqual(body["campaign_id"], 77)
        self.assertEqual(body["transparency_plan"]["total_allocated_inr"], 50000.0)
        insert_call = [c for c in captured_calls if "INSERT INTO campaigns" in c[0]][0]
        saved_json = insert_call[1][-1]
        self.assertEqual(json.loads(saved_json)["allocations"][0]["expense_name"], "Pump")

        # campaign_detail deserializes stored transparency_plan_json cleanly
        stored_camp = {
            "id": 77,
            "title": "Rural Water Grid",
            "description": "Installing clean drinking water purification units.",
            "goal_amount": 50000,
            "current_amount": 0,
            "currency": "INR",
            "creator_id": 2,
            "creator_name": "bob",
            "status": "approved",
            "is_active": 1,
            "donation_count": 0,
            "transparency_plan_json": saved_json,
            "created_at": datetime.now().isoformat(),
        }
        with patch("routes.campaigns.query_db", side_effect=[stored_camp, []]):
            detail = self.client.get("/api/campaigns/77")
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.get_json()["campaign"]["transparency_plan"]["allocations"][0]["amount"], 50000.0)

    def test_alembic_0003_and_fastapi_campaign_transparency_persistence(self):
        with tempfile.TemporaryDirectory() as tmpdir, patch.dict(
            os.environ,
            {
                "JWT_SECRET_KEY": "synthetic-tp-v2-jwt-secret-32bytes!",
                "SECRET_KEY": "synthetic-tp-v2-app-secret-32bytes!!",
            },
            clear=False,
        ):
            db_url = f"sqlite:///{(Path(tmpdir) / 'tp_v2.db').as_posix()}"
            alembic_cfg = AlembicConfig(os.path.join(BACKEND_DIR, "alembic.ini"))
            alembic_cfg.set_main_option("sqlalchemy.url", db_url)
            command.upgrade(alembic_cfg, "head")

            engine = create_engine_for_url(db_url)
            try:
                SessionLocal = create_session_factory(db_url)
                SessionLocal.configure(bind=engine)
                with SessionLocal() as db:
                    user = User(
                        username="tp_creator",
                        email="tp@example.com",
                        password_hash=hash_password("Pass@123"),
                        is_admin=False,
                        profile_complete=True,
                        token_version=1,
                    )
                    admin = User(
                        username="tp_admin",
                        email="tp_admin@example.com",
                        password_hash=hash_password("Admin@123"),
                        is_admin=True,
                        profile_complete=True,
                        token_version=1,
                    )
                    db.add_all([user, admin])
                    db.commit()
                    uid = user.id
                    admin_id = admin.id

                v2_app = create_fastapi_app()

                def _override_db():
                    db = SessionLocal()
                    try:
                        yield db
                    finally:
                        db.close()

                v2_app.dependency_overrides[get_db] = _override_db
                v2_app.dependency_overrides[get_campaign_service] = get_campaign_orm_service
                headers = {
                    "Authorization": f"Bearer {create_actor_token(CurrentActor(user_id=uid, username='tp_creator', is_admin=False, profile_complete=True))}"
                }
                with TestClient(v2_app) as c:
                    res = c.post(
                        "/api/v2/campaigns",
                        headers=headers,
                        json={
                            "title": "Clinic Inverter Unit",
                            "description": "Solar backup installation for village health center.",
                            "goal_amount": 40000,
                            "transparency_plan": {
                                "allocations": [{"expense_name": "Battery Bank", "amount": 40000}],
                                "milestones": [{"title": "Delivery", "target_date": "2027-03-01", "description": "Hospital handoff"}],
                            },
                        },
                    )
                    self.assertEqual(res.status_code, 201)
                    camp_data = res.json()["campaign"]
                    self.assertEqual(camp_data["transparency_plan"]["total_allocated_inr"], 40000.0)
                    self.assertEqual(camp_data["transparency_plan"]["milestones"][0]["title"], "Delivery")

                # Verify GET /api/v2/admin/campaigns enforces live DB admin RBAC and returns synced campaigns
                forged_headers = {
                    "Authorization": f"Bearer {create_actor_token(CurrentActor(user_id=uid, username='tp_creator', is_admin=True, profile_complete=True))}"
                }
                admin_headers = {
                    "Authorization": f"Bearer {create_actor_token(CurrentActor(user_id=admin_id, username='tp_admin', is_admin=True, profile_complete=True))}"
                }
                with TestClient(v2_app) as c_admin:
                    self.assertEqual(c_admin.get("/api/v2/admin/campaigns", headers=forged_headers).status_code, 403)
                    listed = c_admin.get("/api/v2/admin/campaigns", headers=admin_headers)
                    self.assertEqual(listed.status_code, 200)
                    self.assertGreaterEqual(listed.json()["count"], 1)

                # Verify v2_sync upserts MySQL campaign row into v2 SQLite DB cleanly
                with patch("v2_sync._resolved_v2_db_url", return_value=db_url):
                    synced_ok = v2_sync.sync_campaign_row_to_v2(
                        {
                            "id": 99,
                            "title": "Mirrored MySQL Campaign",
                            "description": "Synced from Flask MySQL to v2 DB",
                            "goal_amount": 30000,
                            "current_amount": 0,
                            "currency": "INR",
                            "creator_id": uid,
                            "status": "pending",
                            "is_active": 1,
                            "risk_flagged": 0,
                        },
                        {"id": uid, "username": "tp_creator", "email": "tp@example.com"},
                    )
                    self.assertTrue(synced_ok)
                with SessionLocal() as db:
                    mirrored = db.get(Campaign, 99)
                    self.assertIsNotNone(mirrored)
                    self.assertEqual(mirrored.title, "Mirrored MySQL Campaign")

                # Verify clean downgrade to 0002 & re-upgrade to 0003
                command.downgrade(alembic_cfg, "0002_add_user_token_version")
                command.upgrade(alembic_cfg, "head")
            finally:
                engine.dispose()


if __name__ == "__main__":
    unittest.main()
