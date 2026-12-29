"""Phase 4 unit and HTTP integration tests for the parallel CrowdShield AI FastAPI layer."""

import os
import sys
import unittest
from unittest.mock import patch

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from fastapi.testclient import TestClient

from fastapi_app.core.dependencies import (
    CurrentActor,
    create_actor_token,
    get_campaign_repository,
    require_admin_actor,
    require_authenticated_actor,
)
from fastapi_app.core.errors import DatabaseUnavailableError
from fastapi_app.main import create_fastapi_app


class FakeCampaignRepository:
    """In-memory repository proving FastAPI dependency injection without requiring live MySQL."""

    def __init__(self, rows=None, fail_db=False):
        self.rows = [dict(r) for r in (rows or [])]
        self.fail_db = fail_db
        self.next_id = max((int(r["id"]) for r in self.rows), default=0) + 1

    def list_public_campaigns(self, search="", filter_by="all", sort_by="newest"):
        if self.fail_db:
            raise DatabaseUnavailableError()
        items = [r for r in self.rows if r["status"] == "approved" and r.get("is_active", True)]
        if search:
            q = search.strip().lower()
            items = [r for r in items if q in r["title"].lower() or q in r["description"].lower()]
        if filter_by == "active":
            items = [r for r in items if float(r["current_amount"]) < float(r["goal_amount"])]
        elif filter_by == "funded":
            items = [r for r in items if float(r["current_amount"]) >= float(r["goal_amount"])]
        if sort_by == "funded":
            items.sort(key=lambda r: (float(r["current_amount"]), r["id"]), reverse=True)
        elif sort_by == "goal":
            items.sort(key=lambda r: (float(r["goal_amount"]), r["id"]), reverse=True)
        else:
            items.sort(key=lambda r: r["id"], reverse=True)
        return [dict(r) for r in items]

    def get_campaign_by_id(self, campaign_id):
        if self.fail_db:
            raise DatabaseUnavailableError()
        for r in self.rows:
            if int(r["id"]) == int(campaign_id):
                return dict(r)
        return None

    def create_campaign(self, creator_id, title, description, goal_amount, currency="INR"):
        if self.fail_db:
            raise DatabaseUnavailableError()
        new_id = self.next_id
        self.next_id += 1
        self.rows.append(
            {
                "id": new_id,
                "creator_id": creator_id,
                "creator_username": f"user_{creator_id}",
                "title": title,
                "description": description,
                "goal_amount": float(goal_amount),
                "current_amount": 0.0,
                "currency": currency,
                "status": "pending",
                "is_active": True,
                "risk_flagged": False,
                "donation_count": 0,
                "updated_at": None,
            }
        )
        return new_id


class FastAPIPhase4Tests(unittest.TestCase):
    def setUp(self):
        self.seed_rows = [
            {
                "id": 1,
                "creator_id": 10,
                "creator_username": "ananya",
                "title": "Rural Solar Microgrid",
                "description": "Clean electricity access for 120 rural households in Karnataka.",
                "goal_amount": 50000.0,
                "current_amount": 25000.0,
                "currency": "INR",
                "status": "approved",
                "is_active": True,
                "risk_flagged": False,
                "donation_count": 7,
                "updated_at": None,
            },
            {
                "id": 2,
                "creator_id": 10,
                "creator_username": "ananya",
                "title": "Legacy USD Medical Aid",
                "description": "Historical USD-denominated relief effort preserved without mutating values.",
                "goal_amount": 100.0,
                "current_amount": 100.0,
                "currency": "USD",
                "status": "approved",
                "is_active": True,
                "risk_flagged": False,
                "donation_count": 2,
                "updated_at": None,
            },
            {
                "id": 3,
                "creator_id": 11,
                "creator_username": "rahul",
                "title": "Pending Review Water Filter",
                "description": "Community water purification campaign awaiting moderator review.",
                "goal_amount": 15000.0,
                "current_amount": 0.0,
                "currency": "INR",
                "status": "pending",
                "is_active": True,
                "risk_flagged": False,
                "donation_count": 0,
                "updated_at": None,
            },
        ]
        self.fake_repo = FakeCampaignRepository(self.seed_rows)
        self.app = create_fastapi_app()
        self.app.dependency_overrides[get_campaign_repository] = lambda: self.fake_repo
        self.client = TestClient(self.app)

    def tearDown(self):
        self.app.dependency_overrides.clear()

    def test_health_endpoint_exposes_safe_metadata_without_secrets(self):
        res = self.client.get("/api/v2/health", headers={"X-Request-ID": "req-health-1"})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.headers.get("X-Request-ID"), "req-health-1")
        data = res.json()
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["default_currency"], "INR")
        self.assertEqual(data["payment_currency"], "INR")
        self.assertNotIn("secret_key", str(data).lower())

    def test_openapi_docs_and_schema_available(self):
        docs_res = self.client.get("/docs")
        schema_res = self.client.get("/openapi.json")
        self.assertEqual(docs_res.status_code, 200)
        self.assertEqual(schema_res.status_code, 200)
        self.assertIn("/api/v2/campaigns", schema_res.json()["paths"])

    def test_list_campaigns_returns_approved_with_inr_conversion(self):
        res = self.client.get("/api/v2/campaigns")
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["count"], 2)
        self.assertEqual(body["display_currency"], "INR")

        legacy_item = next(item for item in body["items"] if item["id"] == 2)
        self.assertEqual(legacy_item["currency"], "USD")
        self.assertEqual(legacy_item["goal_amount"], 100.0)
        self.assertGreater(legacy_item["goal_amount_inr"], 100.0)
        self.assertTrue(legacy_item["is_funded"])
        self.assertEqual(legacy_item["progress_percent"], 100.0)

    def test_get_campaign_hides_pending_from_public_but_allows_owner_and_admin(self):
        anon_res = self.client.get("/api/v2/campaigns/3")
        self.assertEqual(anon_res.status_code, 404)

        owner_token = create_actor_token(
            CurrentActor(user_id=11, username="rahul", is_admin=False, profile_complete=True)
        )
        owner_res = self.client.get(
            "/api/v2/campaigns/3",
            headers={"Authorization": f"Bearer {owner_token}"},
        )
        self.assertEqual(owner_res.status_code, 200)
        self.assertEqual(owner_res.json()["status"], "pending")

        admin_token = create_actor_token(
            CurrentActor(user_id=1, username="admin", is_admin=True, profile_complete=True)
        )
        admin_res = self.client.get(
            "/api/v2/campaigns/3",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        self.assertEqual(admin_res.status_code, 200)

    def test_create_campaign_unauthorized_without_token_or_with_tampered_token(self):
        payload = {
            "title": "Clinic Generator Support",
            "description": "Emergency backup generator for rural primary clinic.",
            "goal_amount": 25000,
        }
        missing_res = self.client.post("/api/v2/campaigns", json=payload)
        self.assertEqual(missing_res.status_code, 401)
        self.assertEqual(missing_res.json()["code"], "unauthorized")

        tampered_res = self.client.post(
            "/api/v2/campaigns",
            json=payload,
            headers={"Authorization": "Bearer fake.tampered.signature"},
        )
        self.assertEqual(tampered_res.status_code, 401)

    def test_create_campaign_expired_token_rejected(self):
        expired_token = create_actor_token(
            CurrentActor(user_id=10, username="ananya", is_admin=False, profile_complete=True),
            ttl_seconds=-10,
        )
        res = self.client.post(
            "/api/v2/campaigns",
            json={
                "title": "Expired Token Test",
                "description": "Should reject expired bearer token cleanly.",
                "goal_amount": 1000,
            },
            headers={"Authorization": f"Bearer {expired_token}"},
        )
        self.assertEqual(res.status_code, 401)

    def test_create_campaign_forbidden_for_incomplete_profile(self):
        self.app.dependency_overrides[require_authenticated_actor] = lambda: CurrentActor(
            user_id=12,
            username="newuser",
            is_admin=False,
            profile_complete=False,
        )
        res = self.client.post(
            "/api/v2/campaigns",
            json={
                "title": "Library Book Drive",
                "description": "Purchasing 500 regional language textbooks for students.",
                "goal_amount": 12000,
            },
        )
        self.assertEqual(res.status_code, 403)
        self.assertEqual(res.json()["code"], "forbidden")

    def test_create_campaign_invalid_inputs_return_422(self):
        token = create_actor_token(
            CurrentActor(user_id=10, username="ananya", is_admin=False, profile_complete=True)
        )
        headers = {"Authorization": f"Bearer {token}"}

        # Whitespace-only title, short description, and goal below ₹100 minimum
        res = self.client.post(
            "/api/v2/campaigns",
            json={
                "title": "   ",
                "description": "short",
                "goal_amount": 50,
            },
            headers=headers,
        )
        self.assertEqual(res.status_code, 422)
        body = res.json()
        self.assertEqual(body["code"], "request_validation_error")
        self.assertEqual(len(body["detail"]), 3)

        # Reject USD creation on new campaigns cleanly via schema literal constraint
        usd_res = self.client.post(
            "/api/v2/campaigns",
            json={
                "title": "Valid Title Here",
                "description": "Detailed valid campaign description exceeding ten chars.",
                "goal_amount": 5000,
                "currency": "USD",
            },
            headers=headers,
        )
        self.assertEqual(usd_res.status_code, 422)

    def test_create_campaign_success_returns_201_pending_inr(self):
        token = create_actor_token(
            CurrentActor(user_id=10, username="ananya", is_admin=False, profile_complete=True)
        )
        res = self.client.post(
            "/api/v2/campaigns",
            json={
                "title": "  School Science Lab  ",
                "description": "  Equipping a rural high school with microscopes and kits.  ",
                "goal_amount": 45000,
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        self.assertEqual(res.status_code, 201)
        data = res.json()
        self.assertEqual(data["message"], "Campaign submitted for admin approval.")
        campaign = data["campaign"]
        self.assertEqual(campaign["id"], 4)
        self.assertEqual(campaign["title"], "School Science Lab")
        self.assertEqual(campaign["currency"], "INR")
        self.assertEqual(campaign["goal_amount_inr"], 45000.0)
        self.assertEqual(campaign["status"], "pending")
        self.assertEqual(campaign["progress_percent"], 0.0)

    def test_database_unavailable_returns_safe_503_without_leaking_sql(self):
        self.fake_repo.fail_db = True
        res = self.client.get("/api/v2/campaigns")
        self.assertEqual(res.status_code, 503)
        self.assertEqual(res.json()["code"], "database_unavailable")
        self.assertNotIn("SELECT", res.json()["error"])

    def test_require_admin_actor_blocks_non_admin(self):
        token = create_actor_token(
            CurrentActor(user_id=10, username="ananya", is_admin=False, profile_complete=True)
        )
        # Verify dependency chain directly via isolated route
        from fastapi import Depends

        @self.app.get("/api/v2/_test-admin")
        def _admin_probe(actor: CurrentActor = Depends(require_admin_actor)):
            return {"admin": actor.username}

        non_admin_res = self.client.get(
            "/api/v2/_test-admin",
            headers={"Authorization": f"Bearer {token}"},
        )
        self.assertEqual(non_admin_res.status_code, 403)

        admin_token = create_actor_token(
            CurrentActor(user_id=1, username="admin", is_admin=True, profile_complete=True)
        )
        admin_res = self.client.get(
            "/api/v2/_test-admin",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        self.assertEqual(admin_res.status_code, 200)
        self.assertEqual(admin_res.json(), {"admin": "admin"})

    def test_campaign_repository_parameterizes_sql_filters_safely(self):
        from fastapi_app.repositories.campaign_repo import CampaignRepository

        repo = CampaignRepository()
        with patch("fastapi_app.repositories.campaign_repo.query_db", return_value=[]) as mock_q:
            rows = repo.list_public_campaigns(search="solar' OR 1=1--", filter_by="active", sort_by="goal")
        self.assertEqual(rows, [])
        sql, params = mock_q.call_args.args
        self.assertIn("c.title LIKE %s", sql)
        self.assertIn("ORDER BY c.goal_amount DESC, c.id DESC", sql)
        self.assertNotIn("OR 1=1", sql)
        self.assertEqual(params, ("%solar' OR 1=1--%", "%solar' OR 1=1--%"))


if __name__ == "__main__":
    unittest.main()
