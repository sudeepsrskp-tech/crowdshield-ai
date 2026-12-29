"""Phase 8 tests: ML feature validation, holdout metrics, NetworkX graphs & human review."""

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
from pydantic import ValidationError

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from fastapi_app.core.dependencies import CurrentActor, create_actor_token
from fastapi_app.core.security import hash_password
from fastapi_app.db import (
    AuditLog,
    Campaign,
    Donation,
    FraudRiskEvent,
    RiskAssessment,
    User,
    create_engine_for_url,
    create_session_factory,
    get_db,
)
from fastapi_app.main import create_fastapi_app
from fastapi_app.ml import (
    FEATURE_NAMES,
    AnomalyDetectorV2,
    AnomalyFeatureInput,
    analyze_campaign_network,
)


class MLAndGraphPhase8Tests(unittest.TestCase):
    def setUp(self):
        self._env_patch = patch.dict(
            os.environ,
            {
                "JWT_SECRET_KEY": "synthetic-phase8-jwt-test-secret-32bytes!",
                "SECRET_KEY": "synthetic-phase8-app-secret-key-32bytes!!",
            },
            clear=False,
        )
        self._env_patch.start()

        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "phase8_ml_graph.db"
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
                username="admin_p8",
                email="admin_p8@example.com",
                password_hash=hash_password("Admin@123"),
                is_admin=True,
                profile_complete=True,
                token_version=1,
            )
            creator = User(
                username="creator_p8",
                email="creator_p8@example.com",
                password_hash=hash_password("Pass@123"),
                is_admin=False,
                profile_complete=True,
                token_version=1,
            )
            donor_a = User(
                username="donor_a_p8",
                email="donor_a_p8@example.com",
                password_hash=hash_password("Pass@123"),
                is_admin=False,
                profile_complete=True,
                token_version=1,
            )
            donor_b = User(
                username="donor_b_p8",
                email="donor_b_p8@example.com",
                password_hash=hash_password("Pass@123"),
                is_admin=False,
                profile_complete=True,
                token_version=1,
            )
            db.add_all([admin, creator, donor_a, donor_b])
            db.flush()

            camp1 = Campaign(
                title="Rural Solar Irrigation",
                description="Solar pumps for smallholder farmers in Tumkur.",
                goal_amount=Decimal("50000.00"),
                current_amount=Decimal("26500.00"),
                currency="INR",
                creator_id=creator.id,
                status="approved",
                is_active=True,
            )
            camp2 = Campaign(
                title="Village Library Books",
                description="Regional science books for rural high school students.",
                goal_amount=Decimal("20000.00"),
                current_amount=Decimal("2000.00"),
                currency="INR",
                creator_id=donor_b.id,
                status="approved",
                is_active=True,
            )
            db.add_all([camp1, camp2])
            db.flush()

            # Synthetic donations creating self-donation, high concentration, and shared-donor cluster
            d1 = Donation(
                amount=Decimal("25000.00"),
                currency="INR",
                campaign_id=camp1.id,
                donor_id=donor_a.id,
                payment_method="upi",
                payment_status="paid",
                is_suspicious=True,
                anomaly_score=-0.62,
                risk_level="Medium",
                risk_reasons='["UNUSUAL_DONATION_AMOUNT"]',
                review_status="pending_review",
            )
            d2 = Donation(
                amount=Decimal("1000.00"),
                currency="INR",
                campaign_id=camp1.id,
                donor_id=creator.id,  # Self-donation lead
                payment_method="upi",
                payment_status="paid",
            )
            d3 = Donation(
                amount=Decimal("500.00"),
                currency="INR",
                campaign_id=camp1.id,
                donor_id=donor_b.id,
                payment_method="card",
                payment_status="paid",
            )
            # Link donor_a + donor_b also to camp2 -> SHARED_DONOR_CLUSTER (>=2 shared donors)
            d4 = Donation(
                amount=Decimal("1000.00"),
                currency="INR",
                campaign_id=camp2.id,
                donor_id=donor_a.id,
                payment_method="upi",
                payment_status="paid",
            )
            d5 = Donation(
                amount=Decimal("1000.00"),
                currency="INR",
                campaign_id=camp2.id,
                donor_id=donor_b.id,
                payment_method="upi",
                payment_status="paid",
            )
            db.add_all([d1, d2, d3, d4, d5])
            db.flush()

            ra = RiskAssessment(
                entity_type="donation",
                entity_id=d1.id,
                model_version="iforest-v2-inr-6f",
                raw_anomaly_score=-0.62,
                risk_band="Medium",
                is_calibrated=False,
                reason_codes=["UNUSUAL_DONATION_AMOUNT"],
            )
            evt = FraudRiskEvent(
                entity_type="donation",
                entity_id=d1.id,
                user_id=donor_a.id,
                event_type="donation_risk",
                risk_score=-0.62,
                risk_level="Medium",
                reason_codes='["UNUSUAL_DONATION_AMOUNT"]',
                review_status="pending_review",
            )
            db.add_all([ra, evt])
            db.commit()

            self.admin_id = admin.id
            self.donor_id = donor_a.id
            self.camp1_id = camp1.id
            self.camp2_id = camp2.id
            self.d1_id = d1.id
            self.evt_id = evt.id

        self.admin_headers = {
            "Authorization": f"Bearer {create_actor_token(CurrentActor(user_id=self.admin_id, username='admin_p8', is_admin=True, profile_complete=True))}"
        }
        self.donor_headers = {
            "Authorization": f"Bearer {create_actor_token(CurrentActor(user_id=self.donor_id, username='donor_a_p8', is_admin=False, profile_complete=True))}"
        }

    def tearDown(self):
        self.app.dependency_overrides.clear()
        self.engine.dispose()
        self._tmpdir.cleanup()
        self._env_patch.stop()

    def test_feature_schema_excludes_pii_and_rejects_invalid_values(self):
        for forbidden in ("email", "phone", "city", "country", "username", "full_name"):
            self.assertNotIn(forbidden, FEATURE_NAMES)

        with self.assertRaises(ValidationError):
            AnomalyFeatureInput(amount_inr=-100.0, hour_of_day=12)
        with self.assertRaises(ValidationError):
            AnomalyFeatureInput(amount_inr=float("nan"), hour_of_day=12)
        with self.assertRaises(ValidationError):
            AnomalyFeatureInput(amount_inr=500.0, hour_of_day=26)

    def test_detector_v2_trains_holdout_evaluates_metrics_and_persists_artifact(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            artifact = Path(tmpdir) / "ml_v2_test.joblib"
            det = AnomalyDetectorV2(artifact_path=artifact)
            metrics = det.train_and_evaluate()

            self.assertGreater(metrics["train_size"], metrics["test_size"])
            self.assertGreaterEqual(metrics["precision"], 0.70)
            self.assertGreaterEqual(metrics["recall"], 0.70)
            self.assertGreaterEqual(metrics["pr_auc"], 0.75)
            self.assertLessEqual(metrics["false_positive_rate"], 0.15)
            self.assertEqual(metrics["late_night_small_raw_fp"], 0)

            det.save()
            reloaded = AnomalyDetectorV2(artifact_path=artifact)
            status = reloaded.get_status()
            self.assertTrue(status["model_loaded"])
            self.assertFalse(status["is_calibrated"])
            self.assertEqual(status["evaluation_metrics"]["test_size"], metrics["test_size"])

            # Normal INR donation stays Low without false accusation
            normal = reloaded.score_transaction(
                AnomalyFeatureInput(amount_inr=1200.0, campaign_avg_inr=1500.0, hour_of_day=14)
            )
            self.assertEqual(normal["risk_band"], "Low")
            self.assertFalse(normal["is_calibrated"])
            self.assertIn("not a fraud probability", normal["disclaimer"].lower())

            # Extreme INR spike + velocity gets flagged with transparent reason codes
            anomalous = reloaded.score_transaction(
                AnomalyFeatureInput(
                    amount_inr=600_000.0,
                    campaign_avg_inr=2000.0,
                    campaign_donation_count=10,
                    frequency_1h=8,
                    payment_failures_1h=4,
                    account_changes_30m=3,
                    hour_of_day=3,
                )
            )
            self.assertEqual(anomalous["risk_band"], "High")
            self.assertIn("UNUSUAL_DONATION_AMOUNT", anomalous["reason_codes"])
            self.assertIn("UNUSUAL_DONATION_FREQUENCY", anomalous["reason_codes"])
            self.assertIn("REPEATED_PAYMENT_FAILURES", anomalous["reason_codes"])

    def test_networkx_analyzer_detects_concentration_self_funding_and_shared_donors(self):
        result = analyze_campaign_network(
            target_campaign_id=1,
            target_creator_id=20,
            donations=[
                {"campaign_id": 1, "donor_id": 100, "amount": 9000, "currency": "INR"},
                {"campaign_id": 1, "donor_id": 20, "amount": 500, "currency": "INR"},
                {"campaign_id": 1, "donor_id": 101, "amount": 500, "currency": "INR"},
                {"campaign_id": 2, "donor_id": 100, "amount": 500, "currency": "INR"},
                {"campaign_id": 2, "donor_id": 101, "amount": 500, "currency": "INR"},
            ],
        )
        self.assertEqual(result["unique_donors"], 3)
        self.assertEqual(result["self_donation_count"], 1)
        self.assertAlmostEqual(result["donor_concentration_ratio"], 0.9, places=2)
        self.assertIn("SELF_DONATION_PATTERN", result["graph_signals"])
        self.assertIn("HIGH_DONOR_CONCENTRATION", result["graph_signals"])
        self.assertIn("SHARED_DONOR_CLUSTER", result["graph_signals"])
        self.assertIn("never prove fraud", result["disclaimer"].lower())

    def test_admin_ml_graph_and_human_review_endpoints_enforce_rbac_and_audit(self):
        # Non-admin blocked cleanly (403)
        self.assertEqual(self.client.get("/api/v2/admin/ml/status", headers=self.donor_headers).status_code, 403)
        self.assertEqual(
            self.client.get(f"/api/v2/admin/campaigns/{self.camp1_id}/graph-risk", headers=self.donor_headers).status_code,
            403,
        )

        # Admin ML status exposes version, uncalibrated flag & holdout metrics
        st = self.client.get("/api/v2/admin/ml/status", headers=self.admin_headers)
        self.assertEqual(st.status_code, 200)
        st_body = st.json()
        self.assertTrue(st_body["model_loaded"])
        self.assertFalse(st_body["is_calibrated"])
        self.assertIn("pr_auc", st_body["evaluation_metrics"])

        # Admin dry-run score endpoint rejects invalid input (422) and scores valid sample (200)
        bad_score = self.client.post(
            "/api/v2/admin/ml/score",
            json={"amount_inr": -50, "hour_of_day": 10},
            headers=self.admin_headers,
        )
        self.assertEqual(bad_score.status_code, 422)

        ok_score = self.client.post(
            "/api/v2/admin/ml/score",
            json={"amount_inr": 350000, "campaign_avg_inr": 1500, "frequency_1h": 6, "hour_of_day": 2},
            headers=self.admin_headers,
        )
        self.assertEqual(ok_score.status_code, 200)
        self.assertFalse(ok_score.json()["is_calibrated"])

        # Admin graph-risk endpoint computes NetworkX component + signals + stored assessments
        graph_res = self.client.get(f"/api/v2/admin/campaigns/{self.camp1_id}/graph-risk", headers=self.admin_headers)
        self.assertEqual(graph_res.status_code, 200)
        gbody = graph_res.json()
        self.assertIn("SELF_DONATION_PATTERN", gbody["graph_signals"])
        self.assertIn("SHARED_DONOR_CLUSTER", gbody["graph_signals"])
        self.assertEqual(len(gbody["recent_assessments"]), 1)

        # Admin human review clears false positive and creates immutable AuditLog
        rev_res = self.client.post(
            f"/api/v2/admin/risk-events/{self.evt_id}/review",
            json={"decision": "cleared", "notes": "Verified school parent association contribution"},
            headers=self.admin_headers,
        )
        self.assertEqual(rev_res.status_code, 200)
        self.assertEqual(rev_res.json()["review_status"], "cleared")

        with self.SessionLocal() as db:
            don = db.get(Donation, self.d1_id)
            self.assertFalse(don.is_suspicious)
            self.assertEqual(don.review_status, "false_positive_cleared")
            self.assertTrue(
                db.query(AuditLog).filter(AuditLog.action == "ADMIN_RISK_EVENT_REVIEWED").count() >= 1
            )


if __name__ == "__main__":
    unittest.main()
