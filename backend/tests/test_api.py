import os
import sys
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch, MagicMock
from werkzeug.security import generate_password_hash

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import hmac
import hashlib
import keystroke as ks
import currency as cur_helper
import payment_gateway as pg
from config import Config
from ml_model import AnomalyDetector, detector
from app import create_app


def _solve_pow_sync(sample, email, difficulty=4):
    payload = ks.payload_for_pow(sample, email)
    nonce = 0
    while True:
        ok, digest = ks.verify_pow(payload, nonce, difficulty=difficulty)
        if ok:
            return nonce, digest
        nonce += 1


def _make_events(count=8, dwell=90.0, flight=110.0, pause_after=None, backspaces=0, long_press_dwell=None):
    events = []
    t = 0.0
    for i in range(count):
        code = f"Key{chr(65 + (i % 26))}"
        key_dwell = long_press_dwell if (long_press_dwell is not None and i == 2) else dwell
        events.append({"key": code, "type": "down", "t": t})
        events.append({"key": code, "type": "up", "t": t + key_dwell})
        t += key_dwell
        if backspaces > 0 and i == 3:
            for _ in range(backspaces):
                t += 120.0
                events.append({"key": "Backspace", "type": "down", "t": t})
                events.append({"key": "Backspace", "type": "up", "t": t + 75.0})
                t += 75.0
            t += 220.0
        else:
            t += pause_after if (pause_after is not None and i == 3) else flight
    return events


class KeystrokeAndPowTests(unittest.TestCase):
    def test_extract_features_ignores_modifiers_and_caps_idle_pause(self):
        events = [
            {"key": "ShiftLeft", "type": "down", "t": 0.0},
            {"key": "KeyA", "type": "down", "t": 20.0},
            {"key": "KeyA", "type": "up", "t": 110.0},
            {"key": "ShiftLeft", "type": "up", "t": 120.0},
            # 25-second idle distraction before next key
            {"key": "KeyB", "type": "down", "t": 25110.0},
            {"key": "KeyB", "type": "up", "t": 25210.0},
            {"key": "Enter", "type": "down", "t": 25250.0},
        ]
        sample = ks.extract_features(events)
        self.assertEqual(sample["key_count"], 2)
        self.assertEqual(sample["avg_dwell_ms"], 95.0)
        self.assertEqual(sample["avg_flight_ms"], 0.0)
        self.assertEqual(sample["pause_count"], 0)
        self.assertEqual(sample["backspace_count"], 0)
        self.assertEqual(sample["long_press_count"], 0)
        self.assertLess(sample["avg_total_ms"], 2000.0)

    def test_pow_roundtrip(self):
        sample = ks.extract_features(_make_events())
        nonce, digest = _solve_pow_sync(sample, "user@example.com", difficulty=3)
        payload = ks.payload_for_pow(sample, "user@example.com")
        ok, checked = ks.verify_pow(payload, nonce, difficulty=3)
        self.assertTrue(ok)
        self.assertEqual(digest, checked)
        self.assertTrue(digest.startswith("000"))

        bad_ok, _ = ks.verify_pow(payload, nonce + 1, difficulty=6)
        self.assertFalse(bad_ok)

    def test_compare_to_profile_handles_normal_suspicious_and_edge_cases(self):
        baseline = ks.build_profile_from_sample(ks.extract_features(_make_events(count=8, dwell=90.0, flight=110.0)))
        similar = ks.extract_features(_make_events(count=8, dwell=100.0, flight=125.0))
        impostor = ks.extract_features(_make_events(count=8, dwell=320.0, flight=450.0))

        self.assertFalse(ks.is_suspicious(ks.compare_to_profile(similar, baseline)))
        self.assertTrue(ks.is_suspicious(ks.compare_to_profile(impostor, baseline)))

        # Zero flight baseline must not trigger division-by-1 explosion
        zero_flight_profile = {"avg_dwell_ms": 90.0, "avg_flight_ms": 0.0, "avg_total_ms": 1500.0}
        self.assertFalse(ks.is_suspicious(ks.compare_to_profile(similar, zero_flight_profile)))

        # Legacy inflated avg_total_ms > 15000ms must not cause false lockout
        legacy_profile = {"avg_dwell_ms": 90.0, "avg_flight_ms": 110.0, "avg_total_ms": 31858.6}
        self.assertFalse(ks.is_suspicious(ks.compare_to_profile(similar, legacy_profile)))

    def test_normal_typing_evaluation_matches_and_updates_profile(self):
        baseline = ks.build_profile_from_sample(ks.extract_features(_make_events(count=8, dwell=90.0, flight=110.0)))
        normal_sample = ks.extract_features(_make_events(count=8, dwell=98.0, flight=122.0))
        res = ks.evaluate_keystroke(normal_sample, baseline)
        self.assertEqual(res["status"], "match")
        self.assertFalse(res["is_suspicious"])
        self.assertFalse(res["long_press_detected"])
        self.assertTrue(res["should_update_profile"])

    def test_typos_and_backspaces_do_not_deny_or_poison_profile(self):
        baseline = ks.build_profile_from_sample(ks.extract_features(_make_events(count=8, dwell=90.0, flight=110.0)))
        # User makes 2 typos with Backspace and retypes 2 extra chars (10 char keys + 2 backspaces)
        typo_sample = ks.extract_features(_make_events(count=10, dwell=94.0, flight=114.0, backspaces=2))
        self.assertEqual(typo_sample["backspace_count"], 2)
        self.assertEqual(typo_sample["key_count"], 10)

        res = ks.evaluate_keystroke(typo_sample, baseline)
        self.assertEqual(res["status"], "match")
        self.assertTrue(res["typo_detected"])
        self.assertFalse(res["is_suspicious"])
        # Typo sample must not contaminate clean enrolled baseline
        self.assertFalse(res["should_update_profile"])

    def test_pauses_and_typos_never_trigger_suspicious_block(self):
        baseline = ks.build_profile_from_sample(ks.extract_features(_make_events(count=8, dwell=90.0, flight=110.0)))
        noisy_typo_sample = {
            "key_count": 11,
            "avg_dwell_ms": 105.0,
            "avg_flight_ms": 135.0,
            "avg_total_ms": 4200.0,
            "pace_ms_per_key": 380.0,
            "pause_count": 3,
            "avg_pause_ms": 950.0,
            "backspace_count": 3,
            "long_press_count": 0,
            "max_dwell_ms": 130.0,
        }
        res = ks.evaluate_keystroke(noisy_typo_sample, baseline)
        self.assertIn(res["status"], ("match", "uncertain"))
        self.assertFalse(res["is_suspicious"])

    def test_long_key_press_detected_and_not_proof_of_identity(self):
        baseline = ks.build_profile_from_sample(ks.extract_features(_make_events(count=8, dwell=90.0, flight=110.0)))
        # Legitimate user holds one key unusually long (800ms) while other timing matches
        accidental_long = ks.extract_features(_make_events(count=8, dwell=90.0, flight=110.0, long_press_dwell=800.0))
        self.assertEqual(accidental_long["long_press_count"], 1)
        self.assertEqual(accidental_long["max_dwell_ms"], 800.0)

        res_accidental = ks.evaluate_keystroke(accidental_long, baseline)
        self.assertTrue(res_accidental["long_press_detected"])
        self.assertEqual(res_accidental["status"], "uncertain")
        self.assertFalse(res_accidental["is_suspicious"])
        self.assertIn("unusually_long_key_press", res_accidental["reasons"])

        # Impostor also has a long press but wrong cadence -> long press never grants match
        impostor_with_long = ks.extract_features(_make_events(count=8, dwell=280.0, flight=400.0, long_press_dwell=850.0))
        res_impostor = ks.evaluate_keystroke(impostor_with_long, baseline)
        self.assertNotEqual(res_impostor["status"], "match")
        self.assertTrue(res_impostor["is_suspicious"])

        # Very short sample with a single long press falls back (not proof of identity)
        short_long = ks.extract_features(_make_events(count=2, dwell=800.0, flight=100.0))
        res_short = ks.evaluate_keystroke(short_long, baseline)
        self.assertEqual(res_short["status"], "fallback")
        self.assertTrue(res_short["long_press_detected"])

    def test_uncertain_match_classification(self):
        baseline = ks.build_profile_from_sample(ks.extract_features(_make_events(count=8, dwell=90.0, flight=110.0)))
        # Moderate shift (1.5 <= distance < 2.5) + typing pause -> uncertain
        borderline = ks.extract_features(_make_events(count=8, dwell=175.0, flight=225.0, pause_after=850.0))
        self.assertEqual(borderline["pause_count"], 1)
        res = ks.evaluate_keystroke(borderline, baseline)
        self.assertEqual(res["status"], "uncertain")
        self.assertFalse(res["is_suspicious"])
        self.assertTrue(res["pause_detected"])

    def test_profile_encryption_and_tamper_protection(self):
        profile = ks.build_profile_from_sample(ks.extract_features(_make_events()))
        blob = ks.protect_profile(profile)
        self.assertNotIn("90.0", blob)
        restored = ks.unprotect_profile({"protected_profile": blob, "sample_count": 1})
        self.assertIsNotNone(restored)
        self.assertEqual(restored["avg_dwell_ms"], 90.0)
        self.assertEqual(restored["avg_flight_ms"], 110.0)

        # Tampered ciphertext safely fails closed to None -> fallback
        tampered = blob[:-4] + ("AAAA" if not blob.endswith("AAAA") else "BBBB")
        self.assertIsNone(ks.unprotect_profile({"protected_profile": tampered, "sample_count": 1}))

    def test_email_masking(self):
        self.assertEqual(ks.mask_email("alice@example.com"), "al***@example.com")
        self.assertEqual(ks.mask_email("not-an-email-password"), "[redacted]")


class MlModelTests(unittest.TestCase):
    def test_trained_model_loaded_and_separates_normal_from_anomalies(self):
        status = detector.get_status()
        self.assertTrue(status["model_loaded"])
        self.assertEqual(status["mode"], "IsolationForest")

        is_sus, _ = detector.predict(50.0, 0, 14)
        self.assertFalse(is_sus)
        is_sus, _ = detector.predict(500.0, 1, 18)
        self.assertFalse(is_sus)

        is_sus_big, _ = detector.predict(25000.0, 0, 14)
        self.assertTrue(is_sus_big)
        is_sus_burst, _ = detector.predict(2.0, 12, 3)
        self.assertTrue(is_sus_burst)

    def test_rule_based_fallback(self):
        fallback = AnomalyDetector(model_path="nonexistent_model_path.pkl")
        self.assertEqual(fallback.get_status()["mode"], "rule_based_fallback")
        self.assertEqual(fallback.predict(100, 1, 14), (False, 0.0))
        self.assertTrue(fallback.predict(15000, 1, 14)[0])
        self.assertTrue(fallback.predict(50, 12, 14)[0])
        self.assertTrue(fallback.predict(50, 1, 3)[0])

    def test_risk_level_classification(self):
        self.assertEqual(AnomalyDetector.get_risk_level(False, -0.45), "Low")
        self.assertEqual(AnomalyDetector.get_risk_level(True, -0.60), "Medium")
        self.assertEqual(AnomalyDetector.get_risk_level(True, -0.68), "High")


class ApiRoutesTests(unittest.TestCase):
    def setUp(self):
        self._orig_mode = Config.PAYMENT_GATEWAY_MODE
        Config.PAYMENT_GATEWAY_MODE = "razorpay"
        self.app = create_app()
        self.app.config["TESTING"] = True
        self.client = self.app.test_client()

    def tearDown(self):
        Config.PAYMENT_GATEWAY_MODE = self._orig_mode

    def test_health_and_auth_config(self):
        res = self.client.get("/api/health")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["currency"], "INR")
        self.assertEqual(data["payment_currency"], "INR")
        self.assertIn("pow_difficulty", data)
        self.assertIn("ml", data)

        cfg = self.client.get("/api/auth/config")
        self.assertEqual(cfg.status_code, 200)
        self.assertIn("pow_difficulty", cfg.get_json())

        pay_cfg = self.client.get("/api/payments/config")
        self.assertEqual(pay_cfg.status_code, 200)
        pay_data = pay_cfg.get_json()
        self.assertEqual(pay_data["currency"], "INR")
        self.assertEqual(pay_data["symbol"], "₹")
        self.assertEqual(pay_data["locale"], "en-IN")
        self.assertEqual(pay_data["supported_payment_currencies"], ["INR"])

    def test_register_rejects_bad_pow(self):
        events = _make_events()
        with patch("routes.auth.query_db", return_value=None):
            res = self.client.post("/api/auth/register", json={
                "username": "alice",
                "email": "alice@example.com",
                "password": "secretpassword",
                "keystroke": {"events": events},
                "pow_nonce": "bad",
            })
        self.assertEqual(res.status_code, 400)

    def test_campaign_detail_hides_pending_from_public(self):
        pending_campaign = {
            "id": 10, "title": "Pending Idea", "description": "Details here",
            "goal_amount": 1000, "current_amount": 0, "creator_id": 2,
            "creator_name": "bob", "status": "pending", "is_active": 1,
            "donation_count": 0, "created_at": datetime.now().isoformat(),
        }
        with patch("routes.campaigns.query_db", return_value=pending_campaign):
            res = self.client.get("/api/campaigns/10")
        self.assertEqual(res.status_code, 404)

        # Creator should be able to view their own pending campaign
        with self.client.session_transaction() as sess:
            sess["user_id"] = 2
            sess["is_admin"] = False
        with patch("routes.campaigns.query_db", side_effect=[pending_campaign, []]):
            res_owner = self.client.get("/api/campaigns/10")
        self.assertEqual(res_owner.status_code, 200)
        self.assertEqual(res_owner.get_json()["campaign"]["status"], "pending")

    def test_create_campaign_validation(self):
        with self.client.session_transaction() as sess:
            sess["user_id"] = 2
            sess["is_admin"] = False

        # Incomplete profile should be rejected before campaign creation
        with patch("routes.campaigns.query_db", return_value={"profile_complete": 0, "is_admin": 0}):
            res_incomplete = self.client.post("/api/campaigns", json={
                "title": "Clean Solar Microgrid",
                "description": "Bringing solar power to rural schools.",
                "goal_amount": 5000,
            })
        self.assertEqual(res_incomplete.status_code, 403)
        self.assertEqual(res_incomplete.get_json()["code"], "profile_incomplete")

        with patch("routes.campaigns.query_db", return_value={"profile_complete": 1, "is_admin": 0}):
            res_bad = self.client.post("/api/campaigns", json={
                "title": "Hi", "description": "Too short", "goal_amount": 50,
            })
        self.assertEqual(res_bad.status_code, 400)

        with patch("routes.campaigns.query_db", side_effect=[{"profile_complete": 1, "is_admin": 0}, 42]), \
             patch("fraud_risk.query_db", side_effect=[1, {"cnt": 1}]):
            res_ok = self.client.post("/api/campaigns", json={
                "title": "Clean Solar Microgrid",
                "description": "Bringing solar power to rural schools.",
                "goal_amount": 5000,
            })
        self.assertEqual(res_ok.status_code, 201)
        self.assertEqual(res_ok.get_json()["campaign_id"], 42)

    def test_donate_returns_amount_and_blocks_funded_campaign(self):
        with self.client.session_transaction() as sess:
            sess["user_id"] = 5
            sess["is_admin"] = False

        # Never trust unverified direct browser donation requests
        res_unverified = self.client.post("/api/campaigns/1/donate", json={"amount": 50, "status": "success"})
        self.assertEqual(res_unverified.status_code, 400)
        self.assertEqual(res_unverified.get_json()["code"], "payment_verification_required")

        # Incomplete profile cannot create payment order
        with patch("routes.payments.query_db", return_value={"username": "donor1", "email": "d@ex.com", "profile_complete": 0, "is_admin": 0}), \
             patch("config.Config.RAZORPAY_KEY_ID", "rzp_test_dummy_id_000"), \
             patch("config.Config.RAZORPAY_KEY_SECRET", "test-mock-key-only-000"):
            res_inc = self.client.post("/api/payments/create-order", json={"campaign_id": 1, "amount": 250, "payment_method": "upi"})
        self.assertEqual(res_inc.status_code, 403)
        self.assertEqual(res_inc.get_json()["code"], "profile_incomplete")

        # Funded campaign cannot accept new payment orders
        funded_campaign = {
            "id": 1, "title": "Funded Project", "creator_id": 2,
            "status": "approved", "is_active": 1,
            "goal_amount": 1000.0, "current_amount": 1000.0, "currency": "INR",
        }
        with patch("routes.payments.query_db", side_effect=[
            {"username": "donor1", "email": "d@ex.com", "profile_complete": 1, "is_admin": 0},
            funded_campaign,
        ]), \
             patch("config.Config.RAZORPAY_KEY_ID", "rzp_test_dummy_id_000"), \
             patch("config.Config.RAZORPAY_KEY_SECRET", "test-mock-key-only-000"):
            res_funded = self.client.post("/api/payments/create-order", json={"campaign_id": 1, "amount": 250, "payment_method": "upi"})
        self.assertEqual(res_funded.status_code, 400)
        self.assertIn("goal", res_funded.get_json()["error"].lower())

        # Verified checkout signature completes payment and credits campaign
        active_campaign = {
            "id": 1, "title": "Active Project", "creator_id": 2,
            "status": "approved", "is_active": 1,
            "goal_amount": 1000.0, "current_amount": 200.0, "currency": "INR",
        }
        updated_campaign = dict(active_campaign, current_amount=450.0)
        pending_ptx = {
            "id": 71, "user_id": 5, "campaign_id": 1, "donation_id": None,
            "payment_method": "upi", "amount": 250.0, "amount_paise": 25000,
            "currency": "INR", "provider_order_id": "order_Rzp001", "status": "pending",
        }
        mock_cur2 = MagicMock()
        mock_cur2.fetchone.side_effect = [
            pending_ptx,
            {"username": "donor1", "profile_complete": 1, "is_admin": 0},
            active_campaign,
            {"freq_1h": 0, "payment_failures_1h": 0, "account_changes_30m": 0, "campaign_changes_1h": 0, "verified_disputes": 0, "campaign_donation_count": 1, "campaign_avg_amount": 200.0},
            updated_campaign,
        ]
        mock_cur2.lastrowid = 99
        mock_conn2 = MagicMock()
        mock_conn2.cursor.return_value.__enter__.return_value = mock_cur2

        secret = "test-mock-key-only-000"
        sig = hmac.new(secret.encode("utf-8"), b"order_Rzp001|pay_Rzp001", hashlib.sha256).hexdigest()
        provider_pay = {"id": "pay_Rzp001", "order_id": "order_Rzp001", "status": "captured", "amount": 25000, "currency": "INR", "method": "upi"}
        with patch("config.Config.RAZORPAY_KEY_ID", "rzp_test_dummy_id_000"), \
             patch("config.Config.RAZORPAY_KEY_SECRET", secret), \
             patch("config.Config.RAZORPAY_VERIFY_PROVIDER_API", True), \
             patch("routes.payments.pg.fetch_provider_payment", return_value=provider_pay), \
             patch("routes.payments.get_db", return_value=mock_conn2), \
             patch("routes.payments.detector.predict", return_value=(False, -0.43)):
            res_ok = self.client.post("/api/payments/verify", json={
                "razorpay_order_id": "order_Rzp001",
                "razorpay_payment_id": "pay_Rzp001",
                "razorpay_signature": sig,
            })
        self.assertEqual(res_ok.status_code, 201)
        body = res_ok.get_json()
        self.assertEqual(body["amount"], 250.0)
        self.assertEqual(body["currency"], "INR")
        self.assertEqual(body["amount_inr"], 250.0)
        self.assertEqual(body["payment_method"], "upi")
        self.assertEqual(body["payment_status"], "paid")
        self.assertEqual(body["donation_id"], 99)
        self.assertEqual(body["campaign_current_amount"], 450.0)
        self.assertEqual(body["risk_level"], "Low")
        exec_sqls = " ".join(c[0][0] for c in mock_cur2.execute.call_args_list)
        self.assertIn("INSERT INTO notifications", exec_sqls)

    def test_suspicious_donation_alerts_admin_and_exposes_risk_level(self):
        with self.client.session_transaction() as sess:
            sess["user_id"] = 5
            sess["is_admin"] = False

        active_campaign = {
            "id": 1, "title": "Medical Relief", "creator_id": 2,
            "status": "approved", "is_active": 1,
            "goal_amount": 50000.0, "current_amount": 500.0, "currency": "INR",
        }
        updated_campaign = dict(active_campaign, current_amount=25500.0)
        pending_ptx = {
            "id": 72, "user_id": 5, "campaign_id": 1, "donation_id": None,
            "payment_method": "card", "amount": 25000.0, "amount_paise": 2500000,
            "currency": "INR", "provider_order_id": "order_Rzp002", "status": "pending",
        }
        mock_cur = MagicMock()
        mock_cur.fetchone.side_effect = [
            pending_ptx,
            {"username": "donor1", "profile_complete": 1, "is_admin": 0},
            active_campaign,
            {"freq_1h": 5, "payment_failures_1h": 0, "account_changes_30m": 0, "campaign_changes_1h": 0, "verified_disputes": 0, "campaign_donation_count": 2, "campaign_avg_amount": 250.0},
            updated_campaign,
        ]
        mock_cur.fetchall.return_value = [{"id": 1}]
        mock_cur.lastrowid = 120
        mock_conn = MagicMock()
        mock_conn.cursor.return_value.__enter__.return_value = mock_cur

        secret = "test-mock-key-only-000"
        sig = hmac.new(secret.encode("utf-8"), b"order_Rzp002|pay_Rzp002", hashlib.sha256).hexdigest()
        provider_pay = {"id": "pay_Rzp002", "order_id": "order_Rzp002", "status": "captured", "amount": 2500000, "currency": "INR", "method": "card"}
        with patch("config.Config.RAZORPAY_KEY_ID", "rzp_test_dummy_id_000"), \
             patch("config.Config.RAZORPAY_KEY_SECRET", secret), \
             patch("config.Config.RAZORPAY_VERIFY_PROVIDER_API", True), \
             patch("routes.payments.pg.fetch_provider_payment", return_value=provider_pay), \
             patch("routes.payments.get_db", return_value=mock_conn):
            res = self.client.post("/api/payments/verify", json={
                "razorpay_order_id": "order_Rzp002",
                "razorpay_payment_id": "pay_Rzp002",
                "razorpay_signature": sig,
            })
        self.assertEqual(res.status_code, 201)
        body = res.get_json()
        self.assertTrue(body["is_suspicious"])
        self.assertIn(body["risk_level"], ("Medium", "High"))
        notif_calls = [c for c in mock_cur.execute.call_args_list if "INSERT INTO notifications" in c[0][0]]
        self.assertTrue(any(c[0][1][0] == 1 and "Fraud Alert" in c[0][1][1] for c in notif_calls))

        # Admin donations endpoint returns risk_level, payment_method, and payment_status
        with self.client.session_transaction() as sess:
            sess["user_id"] = 1
            sess["is_admin"] = True
        rows = [{"id": 120, "donor_name": "donor1", "campaign_title": "Medical Relief", "amount": 25000.0, "payment_method": "card", "payment_status": "paid", "anomaly_score": -0.68, "is_suspicious": 1, "donated_at": datetime.now()}]
        with patch("routes.admin.query_db", return_value=rows):
            admin_res = self.client.get("/api/admin/donations")
        self.assertEqual(admin_res.status_code, 200)
        self.assertEqual(admin_res.get_json()[0]["risk_level"], "High")
        self.assertEqual(admin_res.get_json()[0]["payment_method"], "card")
        self.assertEqual(admin_res.get_json()[0]["payment_status"], "paid")

    def test_change_password_resets_or_updates_keystroke_profile(self):
        from werkzeug.security import generate_password_hash
        with self.client.session_transaction() as sess:
            sess["user_id"] = 2
            sess["is_admin"] = False

        user_row = {"id": 2, "password_hash": generate_password_hash("oldpass123")}
        with patch("routes.auth.query_db", side_effect=[user_row, None, None]) as mock_q, \
             patch("fraud_risk.query_db", side_effect=[1, {"cnt": 1}]):
            res = self.client.put("/api/auth/password", json={
                "current_password": "oldpass123",
                "new_password": "newpass456",
                "keystroke": {"events": []},
            })
        self.assertEqual(res.status_code, 200)
        # Expect DELETE FROM keystroke_profiles when no keystroke sample >= 3 was captured
        delete_sql = mock_q.call_args_list[-1][0][0]
        self.assertIn("DELETE FROM keystroke_profiles", delete_sql)

    def test_admin_review_donation_and_notifications_read_all(self):
        with self.client.session_transaction() as sess:
            sess["user_id"] = 1
            sess["is_admin"] = True

        donation_row = {"id": 7, "donor_id": 5, "amount": 12000.0, "campaign_title": "Clean Water", "risk_reasons": '["UNUSUAL_DONATION_AMOUNT"]'}
        with patch("routes.admin.query_db", side_effect=[donation_row, None, None, None]) as mock_q:
            res = self.client.post("/api/admin/donations/7/review", json={"action": "clear"})
        self.assertEqual(res.status_code, 200)
        self.assertFalse(res.get_json()["is_suspicious"])
        self.assertIn("INSERT INTO notifications", mock_q.call_args_list[-1][0][0])

        with patch("routes.notifications.query_db", return_value=None) as mock_nq:
            res_n = self.client.post("/api/notifications/read-all")
        self.assertEqual(res_n.status_code, 200)
        self.assertIn("UPDATE notifications SET is_read=TRUE", mock_nq.call_args_list[0][0][0])


class KeystrokeLoginFlowTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app()
        self.app.config["TESTING"] = True
        self.client = self.app.test_client()
        self.email = "alice@example.com"
        self.password = "SecretPass123!"
        self.user_row = {
            "id": 11,
            "username": "alice",
            "email": self.email,
            "password_hash": generate_password_hash(self.password),
            "is_admin": 0,
            "profile_complete": 1,
        }
        baseline = ks.build_profile_from_sample(ks.extract_features(_make_events(count=8, dwell=90.0, flight=110.0)))
        self.profile_row = {
            "id": 1,
            "user_id": 11,
            "avg_dwell_ms": 0.0,
            "avg_flight_ms": 0.0,
            "avg_total_ms": 0.0,
            "protected_profile": ks.protect_profile(baseline),
            "sample_count": 1,
        }

    def _post_login(self, events=None, features=None, password=None, extra=None):
        sample = features if features is not None else ks.extract_features(events or [])
        nonce, _ = _solve_pow_sync(sample, self.email)
        body = {
            "email": self.email,
            "password": self.password if password is None else password,
            "keystroke": {"features": sample},
            "pow_nonce": nonce,
        }
        if extra:
            body.update(extra)
        return self.client.post("/api/auth/login", json=body)

    def test_normal_login_succeeds_and_updates_encrypted_profile_without_storing_raw_keys(self):
        events = _make_events(count=8, dwell=96.0, flight=118.0)
        with patch("routes.auth.query_db", side_effect=[
            self.user_row,      # SELECT user
            None,               # _active_block
            self.profile_row,   # SELECT keystroke_profiles
            None,               # _log_keystroke
            self.profile_row,   # SELECT existing inside _save_protected_profile
            None,               # UPDATE keystroke_profiles
        ]) as mock_q:
            res = self._post_login(events=events)

        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertTrue(data["authenticated"])
        self.assertEqual(data["biometric_status"], "match")
        # Confirm password / raw keystrokes were never passed into DB calls
        serialized_calls = str(mock_q.call_args_list)
        self.assertNotIn(self.password, serialized_calls)
        self.assertNotIn("KeyA", serialized_calls)

    def test_wrong_password_still_rejected_even_with_matching_keystrokes(self):
        events = _make_events(count=8, dwell=90.0, flight=110.0)
        with patch("routes.auth.query_db", side_effect=[
            self.user_row,  # SELECT user
            None,           # _active_block
            None,           # _log_keystroke auth_failed
            None,           # UPDATE failed_login_attempts
        ]):
            res = self._post_login(events=events, password="WrongPassword!")
        self.assertEqual(res.status_code, 401)
        self.assertEqual(res.get_json()["remaining_attempts"], 2)
        self.assertIn("2 attempts remaining", res.get_json()["error"])
        with self.client.session_transaction() as sess:
            self.assertNotIn("user_id", sess)

    def test_login_with_typos_and_backspaces_succeeds(self):
        events = _make_events(count=10, dwell=94.0, flight=114.0, backspaces=2)
        with patch("routes.auth.query_db", side_effect=[
            self.user_row,      # SELECT user
            None,               # _active_block
            self.profile_row,   # SELECT keystroke_profiles
            None,               # _log_keystroke
        ]):
            res = self._post_login(events=events)
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data["biometric_status"], "match")
        self.assertTrue(data["typo_detected"])

    def test_uncertain_login_and_long_press_offer_retry_or_fallback_without_blocking(self):
        events = _make_events(count=8, dwell=90.0, flight=110.0, long_press_dwell=800.0)
        with patch("routes.auth.query_db", side_effect=[
            self.user_row,      # SELECT user
            None,               # _active_block
            self.profile_row,   # SELECT keystroke_profiles
            None,               # _log_keystroke uncertain
        ]):
            res = self._post_login(events=events)

        self.assertEqual(res.status_code, 202)
        data = res.get_json()
        self.assertFalse(data["authenticated"])
        self.assertEqual(data["biometric_status"], "uncertain")
        self.assertTrue(data["long_press_detected"])
        self.assertTrue(data["can_retry"])
        self.assertTrue(data["can_fallback"])
        token = data["fallback_token"]
        self.assertTrue(token)
        with self.client.session_transaction() as sess:
            self.assertNotIn("user_id", sess)

        # Now confirm fallback login using the issued fallback_token
        with patch("routes.auth.query_db", side_effect=[
            self.user_row,  # SELECT user
            None,           # _active_block
            None,           # _log_keystroke fallback
        ]):
            res_fb = self._post_login(
                features=ks.empty_features(),
                extra={"use_fallback": True, "fallback_token": token},
            )
        self.assertEqual(res_fb.status_code, 200)
        fb_data = res_fb.get_json()
        self.assertTrue(fb_data["authenticated"])
        self.assertEqual(fb_data["biometric_status"], "fallback")
        self.assertEqual(fb_data["fallback_reason"], "user_confirmed_fallback")

    def test_fallback_when_profile_unavailable_or_corrupted_or_autofill(self):
        events = _make_events(count=8, dwell=90.0, flight=110.0)
        # Missing profile -> fallback + auto-enroll clean sample
        with patch("routes.auth.query_db", side_effect=[
            self.user_row,  # SELECT user
            None,           # _active_block
            None,           # SELECT keystroke_profiles -> missing
            None,           # _log_keystroke fallback
            None,           # SELECT existing inside _save_protected_profile
            None,           # INSERT keystroke_profiles
        ]):
            res_missing = self._post_login(events=events)
        self.assertEqual(res_missing.status_code, 200)
        self.assertEqual(res_missing.get_json()["biometric_status"], "fallback")
        self.assertEqual(res_missing.get_json()["fallback_reason"], "profile_unavailable")

        # Corrupted profile -> falls back cleanly instead of crashing
        bad_profile = dict(self.profile_row, protected_profile="corrupted-ciphertext")
        with patch("routes.auth.query_db", side_effect=[
            self.user_row, None, bad_profile, None, bad_profile, None,
        ]):
            res_corrupt = self._post_login(events=events)
        self.assertEqual(res_corrupt.status_code, 200)
        self.assertEqual(res_corrupt.get_json()["biometric_status"], "fallback")

        # Autofill / paste (key_count < 3) -> automatic fallback
        with patch("routes.auth.query_db", side_effect=[
            self.user_row, None, self.profile_row, None,
        ]):
            res_autofill = self._post_login(features=ks.empty_features())
        self.assertEqual(res_autofill.status_code, 200)
        self.assertEqual(res_autofill.get_json()["fallback_reason"], "insufficient_typing_sample")

    def test_tampered_fallback_token_rejected_and_impostor_cannot_bypass(self):
        with patch("routes.auth.query_db", side_effect=[self.user_row, None]):
            res_bad_tok = self._post_login(
                features=ks.empty_features(),
                extra={"use_fallback": True, "fallback_token": "tampered.token.value"},
            )
        self.assertEqual(res_bad_tok.status_code, 401)

        # Passing use_fallback=True without a token cannot bypass a suspicious impostor mismatch
        impostor_events = _make_events(count=8, dwell=320.0, flight=450.0)
        with patch("routes.auth.query_db", side_effect=[
            self.user_row, None, self.profile_row, None, None, None, [],
        ]):
            res_impostor = self._post_login(events=impostor_events, extra={"use_fallback": True})
        self.assertEqual(res_impostor.status_code, 403)

    def test_suspicious_login_enforces_6_hour_block_with_remaining_time(self):
        self.assertEqual(Config.LOGIN_BLOCK_HOURS, 6)
        impostor_events = _make_events(count=8, dwell=320.0, flight=450.0)
        before = datetime.now()
        with patch("routes.auth.query_db", side_effect=[
            self.user_row,      # SELECT user
            None,               # _resolve_active_block
            self.profile_row,   # SELECT keystroke_profiles
            None,               # _log_keystroke suspicious
            None,               # INSERT login_blocks
            None,               # INSERT notifications (user)
            [{"id": 1}],        # SELECT admin users
            None,               # INSERT notifications (admin)
        ]) as mock_q:
            res = self._post_login(events=impostor_events)
        after = datetime.now()

        self.assertEqual(res.status_code, 403)
        data = res.get_json()
        self.assertEqual(data["error"], "Your account is blocked. Please try again later.")
        self.assertTrue(data["is_blocked"])
        self.assertGreater(data["remaining_seconds"], 21500)
        self.assertLessEqual(data["remaining_seconds"], 21600)
        for sensitive in ("suspicious", "keystroke", "biometric", "distance", "threshold"):
            self.assertNotIn(sensitive, data["error"].lower())

        blocked_until = datetime.fromisoformat(data["blocked_until"]).replace(tzinfo=None)
        self.assertGreaterEqual(blocked_until, before + timedelta(hours=5, minutes=59))
        self.assertLessEqual(blocked_until, after + timedelta(hours=6, minutes=1))

        insert_block_calls = [c for c in mock_q.call_args_list if "INSERT INTO login_blocks" in c[0][0]]
        self.assertEqual(len(insert_block_calls), 1)
        stored_until = insert_block_calls[0][0][1][2]
        self.assertGreaterEqual(stored_until, before + timedelta(hours=5, minutes=59))
        self.assertLessEqual(stored_until, after + timedelta(hours=6, minutes=1))
        with self.client.session_transaction() as sess:
            self.assertNotIn("user_id", sess)

    def test_active_6_hour_block_rejects_attempts_without_extending_and_auto_expires(self):
        active_until = datetime.now() + timedelta(hours=4)
        active_block = {
            "id": 44,
            "user_id": 11,
            "blocked_until": active_until,
            "unblocked_early": False,
        }
        with self.client.session_transaction() as sess:
            sess["user_id"] = 11
            sess["is_admin"] = False

        normal_events = _make_events(count=8, dwell=90.0, flight=110.0)
        with patch("routes.auth.query_db", side_effect=[
            self.user_row,  # SELECT user
            active_block,   # _resolve_active_block -> active
        ]) as mock_q:
            res = self._post_login(events=normal_events)

        self.assertEqual(res.status_code, 403)
        data = res.get_json()
        self.assertTrue(data["is_blocked"])
        self.assertGreater(data["remaining_seconds"], 14000)
        returned_until = datetime.fromisoformat(data["blocked_until"]).replace(tzinfo=None)
        self.assertEqual(returned_until, active_until)
        # Ensure repeated Sign In while blocked does not extend/restart block or create duplicate alerts
        self.assertFalse(any("INSERT INTO login_blocks" in c[0][0] for c in mock_q.call_args_list))
        self.assertFalse(any("INSERT INTO notifications" in c[0][0] for c in mock_q.call_args_list))
        with self.client.session_transaction() as sess:
            self.assertNotIn("user_id", sess)

        # Fallback token or wrong password also rejected while block is active
        valid_fallback = ks.create_fallback_token(11, "alice@example.com")
        with patch("routes.auth.query_db", side_effect=[self.user_row, active_block]):
            res_fb = self._post_login(
                features=ks.empty_features(),
                extra={"use_fallback": True, "fallback_token": valid_fallback},
            )
        self.assertEqual(res_fb.status_code, 403)

        with patch("routes.auth.query_db", side_effect=[self.user_row, active_block]):
            res_wrong = self._post_login(password="WrongPassword99!", events=normal_events)
        self.assertEqual(res_wrong.status_code, 403)

        # Once 6 hours pass, block auto-expires and resets failed_login_attempts
        expired_block = {
            "id": 44,
            "user_id": 11,
            "blocked_until": datetime.now() - timedelta(minutes=1),
            "unblocked_early": False,
        }
        locked_user = dict(self.user_row, failed_login_attempts=3)
        with patch("routes.auth.query_db", side_effect=[
            locked_user,        # SELECT user
            expired_block,      # _resolve_active_block -> expired
            None,               # UPDATE login_blocks SET unblocked_early=TRUE
            None,               # UPDATE users SET failed_login_attempts=0
            self.profile_row,   # SELECT keystroke_profiles
            None,               # _log_keystroke match
            self.profile_row,   # _save_protected_profile lookup
            None,               # _save_protected_profile update
        ]) as mock_exp_q:
            res_ok = self._post_login(events=normal_events)

        self.assertEqual(res_ok.status_code, 200)
        self.assertTrue(res_ok.get_json()["authenticated"])
        sqls = [c[0][0] for c in mock_exp_q.call_args_list]
        self.assertTrue(any("UPDATE users SET failed_login_attempts=0" in s for s in sqls))

    def test_admin_explicit_unblock_restores_signin_and_lists_active_blocks(self):
        active_block = {
            "id": 44,
            "user_id": 11,
            "username": "alice",
            "email": "alice@example.com",
            "blocked_until": datetime.now() + timedelta(hours=5),
            "unblocked_early": False,
        }
        with self.client.session_transaction() as sess:
            sess["user_id"] = 1
            sess["is_admin"] = True

        with patch("routes.admin.query_db", return_value=[active_block]) as mock_list_q:
            res_list = self.client.get("/api/admin/login-blocks")
        self.assertEqual(res_list.status_code, 200)
        self.assertEqual(len(res_list.get_json()), 1)
        list_sql = mock_list_q.call_args_list[0][0][0]
        self.assertIn("unblocked_early=FALSE AND lb.blocked_until > NOW()", list_sql)

        with patch("routes.admin.query_db", side_effect=[active_block, None, None, None]) as mock_unblock_q:
            res_unblock = self.client.post("/api/admin/login-blocks/44/unblock")
        self.assertEqual(res_unblock.status_code, 200)
        update_sql, update_params = mock_unblock_q.call_args_list[1][0][:2]
        self.assertIn("UPDATE login_blocks SET unblocked_early=TRUE WHERE user_id=%s", update_sql)
        self.assertEqual(update_params, (11,))
        reset_sql, reset_params = mock_unblock_q.call_args_list[2][0][:2]
        self.assertIn("UPDATE users SET failed_login_attempts=0 WHERE id=%s", reset_sql)
        self.assertEqual(reset_params, (11,))

        self.client.post("/api/auth/logout")
        normal_events = _make_events(count=8, dwell=94.0, flight=112.0)
        unblocked_row = dict(active_block, unblocked_early=True)
        with patch("routes.auth.query_db", side_effect=[
            self.user_row,      # SELECT user
            unblocked_row,      # _resolve_active_block -> unblocked_early=True treated as None
            self.profile_row,   # SELECT keystroke_profiles
            None,               # _log_keystroke match
            self.profile_row,   # SELECT existing inside _save_protected_profile
            None,               # UPDATE keystroke_profiles
        ]):
            res_login = self._post_login(events=normal_events)

        self.assertEqual(res_login.status_code, 200)
        self.assertTrue(res_login.get_json()["authenticated"])
        with self.client.session_transaction() as sess:
            self.assertEqual(sess.get("user_id"), 11)

    def test_typos_and_uncertain_matches_do_not_trigger_block(self):
        typo_events = _make_events(count=10, dwell=94.0, flight=114.0, backspaces=2)
        with patch("routes.auth.query_db", side_effect=[
            self.user_row, None, self.profile_row, None,
        ]) as mock_typo_q:
            res_typo = self._post_login(events=typo_events)
        self.assertEqual(res_typo.status_code, 200)
        self.assertFalse(any("INSERT INTO login_blocks" in c[0][0] for c in mock_typo_q.call_args_list))

        uncertain_events = _make_events(count=8, dwell=175.0, flight=225.0, pause_after=850.0)
        with patch("routes.auth.query_db", side_effect=[
            self.user_row, None, self.profile_row, None,
        ]) as mock_uncertain_q:
            res_uncertain = self._post_login(events=uncertain_events)
        self.assertEqual(res_uncertain.status_code, 202)
        self.assertEqual(res_uncertain.get_json()["biometric_status"], "uncertain")
        self.assertFalse(any("INSERT INTO login_blocks" in c[0][0] for c in mock_uncertain_q.call_args_list))

    def test_fast_bot_typing_detected_as_suspicious_even_against_legacy_profile(self):
        legacy_row = {
            "id": 1,
            "user_id": 11,
            "avg_dwell_ms": 223.61,
            "avg_flight_ms": 456.54,
            "avg_total_ms": 31858.6,
            "protected_profile": None,
            "sample_count": 1,
        }
        bot_events = _make_events(count=8, dwell=2.0, flight=3.0)
        with patch("routes.auth.query_db", side_effect=[
            self.user_row, None, legacy_row, None, None, None, [],
        ]) as mock_q:
            res = self._post_login(events=bot_events)
        self.assertEqual(res.status_code, 403)
        self.assertTrue(res.get_json()["is_blocked"])
        self.assertTrue(any("INSERT INTO login_blocks" in c[0][0] for c in mock_q.call_args_list))

    def test_sustained_long_presses_and_suspicious_typing_with_backspace_trigger_lockout(self):
        # Sustained 900ms key holds across all keys triggers suspicious 6h block
        sustained_long_events = _make_events(count=8, dwell=900.0, flight=110.0)
        with patch("routes.auth.query_db", side_effect=[
            self.user_row, None, self.profile_row, None, None, None, [],
        ]) as mock_long_q:
            res_long = self._post_login(events=sustained_long_events)
        self.assertEqual(res_long.status_code, 403)
        self.assertTrue(any("INSERT INTO login_blocks" in c[0][0] for c in mock_long_q.call_args_list))

        # Impostor typing 3.5x slower with repeated long presses cannot evade lockout via Backspace
        impostor_with_backspace = _make_events(
            count=8, dwell=340.0, flight=520.0, backspaces=2, long_press_dwell=850.0,
        )
        with patch("routes.auth.query_db", side_effect=[
            self.user_row, None, self.profile_row, None, None, None, [],
        ]) as mock_imp_q:
            res_imp = self._post_login(events=impostor_with_backspace)
        self.assertEqual(res_imp.status_code, 403)
        self.assertTrue(any("INSERT INTO login_blocks" in c[0][0] for c in mock_imp_q.call_args_list))

    def test_password_attempt_limit_countdown_blocks_6h_and_auto_expires_resetting_counter(self):
        state = {
            "user": dict(self.user_row, failed_login_attempts=0),
            "blocks": [],
            "notifications": [],
        }

        def fake_query_db(sql, params=(), one=False, commit=False):
            if "SELECT * FROM users WHERE email=%s" in sql:
                return dict(state["user"])
            if "FROM login_blocks" in sql and "unblocked_early=FALSE" in sql and "SELECT" in sql:
                active = [b for b in state["blocks"] if b["user_id"] == params[0] and not b["unblocked_early"]]
                return dict(active[-1]) if active else None
            if "UPDATE users SET failed_login_attempts=%s WHERE id=%s" in sql:
                state["user"]["failed_login_attempts"] = params[0]
                return None
            if "UPDATE users SET failed_login_attempts=0 WHERE id=%s" in sql:
                state["user"]["failed_login_attempts"] = 0
                return None
            if "INSERT INTO login_blocks" in sql:
                state["blocks"].append({
                    "id": len(state["blocks"]) + 1,
                    "user_id": params[0],
                    "reason": params[1],
                    "blocked_until": params[2],
                    "unblocked_early": False,
                })
                return len(state["blocks"])
            if "SELECT id FROM users WHERE is_admin=TRUE" in sql:
                return [{"id": 1}]
            if "INSERT INTO notifications" in sql:
                state["notifications"].append(params)
                return len(state["notifications"])
            if "SELECT * FROM keystroke_profiles" in sql:
                return dict(self.profile_row)
            if "INSERT INTO keystroke_logs" in sql:
                return 1
            if "UPDATE login_blocks SET unblocked_early=TRUE" in sql:
                for b in state["blocks"]:
                    if b["user_id"] == params[0]:
                        b["unblocked_early"] = True
                return None
            return None

        def post_with_fresh_session(pwd, events):
            fresh_client = self.app.test_client()
            sample = ks.extract_features(events)
            nonce, _ = _solve_pow_sync(sample, self.email)
            return fresh_client, fresh_client.post("/api/auth/login", json={
                "email": self.email,
                "password": pwd,
                "keystroke": {"features": sample},
                "pow_nonce": nonce,
            })

        normal_events = _make_events(count=8, dwell=90.0, flight=110.0)
        with patch("routes.auth.query_db", side_effect=fake_query_db):
            # 1st wrong password -> 2 attempts remaining
            _, r1 = post_with_fresh_session("Wrong1!", normal_events)
            self.assertEqual(r1.status_code, 401)
            self.assertEqual(r1.get_json()["remaining_attempts"], 2)
            self.assertIn("2 attempts remaining", r1.get_json()["error"])
            self.assertEqual(state["user"]["failed_login_attempts"], 1)

            # 2nd wrong password (fresh session) -> 1 attempt remaining
            _, r2 = post_with_fresh_session("Wrong2!", normal_events)
            self.assertEqual(r2.status_code, 401)
            self.assertEqual(r2.get_json()["remaining_attempts"], 1)
            self.assertIn("1 attempt remaining", r2.get_json()["error"])
            self.assertEqual(state["user"]["failed_login_attempts"], 2)

            # 3rd wrong password (fresh session) -> blocked for 6 hours
            before = datetime.now()
            _, r3 = post_with_fresh_session("Wrong3!", normal_events)
            after = datetime.now()
            self.assertEqual(r3.status_code, 403)
            self.assertTrue(r3.get_json()["is_blocked"])
            self.assertEqual(len(state["blocks"]), 1)
            original_until = state["blocks"][0]["blocked_until"]
            self.assertGreaterEqual(original_until, before + timedelta(hours=5, minutes=59))
            self.assertLessEqual(original_until, after + timedelta(hours=6, minutes=1))

            # Trying again while blocked (correct or wrong password) rejects and NEVER extends/restarts lockout
            c4, r4 = post_with_fresh_session(self.password, normal_events)
            self.assertEqual(r4.status_code, 403)
            self.assertTrue(r4.get_json()["is_blocked"])
            self.assertEqual(state["blocks"][0]["blocked_until"], original_until)
            self.assertEqual(len(state["blocks"]), 1)
            with c4.session_transaction() as sess:
                self.assertNotIn("user_id", sess)

            # Simulate 6 hours elapsing -> counter resets automatically, wrong password restarts at 2 left, right password succeeds
            state["blocks"][0]["blocked_until"] = datetime.now() - timedelta(seconds=5)
            _, r5_wrong = post_with_fresh_session("WrongAfterExpiry!", normal_events)
            self.assertEqual(r5_wrong.status_code, 401)
            self.assertEqual(r5_wrong.get_json()["remaining_attempts"], 2)
            self.assertEqual(state["user"]["failed_login_attempts"], 1)

            _, r6_ok = post_with_fresh_session(self.password, normal_events)
            self.assertEqual(r6_ok.status_code, 200)
            self.assertTrue(r6_ok.get_json()["authenticated"])
            self.assertEqual(state["user"]["failed_login_attempts"], 0)


class ResponsibleFraudRiskTests(unittest.TestCase):
    def setUp(self):
        self._orig_mode = Config.PAYMENT_GATEWAY_MODE
        Config.PAYMENT_GATEWAY_MODE = "razorpay"
        self.app = create_app()
        self.app.config["TESTING"] = True
        self.client = self.app.test_client()

    def tearDown(self):
        Config.PAYMENT_GATEWAY_MODE = self._orig_mode

    def _signed_headers(self, raw_body, secret="test-webhook-secret", ts=None):
        import hashlib
        import hmac
        import time
        stamp = int(ts if ts is not None else time.time())
        body_bytes = raw_body if isinstance(raw_body, bytes) else raw_body.encode("utf-8")
        sig = hmac.new(secret.encode("utf-8"), f"{stamp}.".encode("utf-8") + body_bytes, hashlib.sha256).hexdigest()
        return {"X-Payment-Signature": f"t={stamp},v1={sig}", "Content-Type": "application/json"}

    def test_normal_activity_and_no_protected_personal_characteristics(self):
        import inspect
        import fraud_risk as fr

        sig_params = set(inspect.signature(fr.assess_donation_risk).parameters.keys())
        for forbidden in ("email", "city", "country", "phone", "address", "full_name", "gender", "age", "race"):
            self.assertNotIn(forbidden, sig_params)

        res = fr.assess_donation_risk(
            amount=50.0, frequency_1h=0, ml_is_suspicious=False, ml_score=-0.43,
            payment_failures_1h=0, account_changes_30m=0, campaign_changes_1h=0, verified_dispute_count=0,
        )
        self.assertFalse(res["is_suspicious"])
        self.assertEqual(res["risk_level"], "Low")
        self.assertEqual(res["reason_codes"], [])
        self.assertEqual(res["review_status"], "none")
        self.assertIsNone(res["flagged_at"])

    def test_false_positive_mitigated_for_late_night_small_legitimate_donation(self):
        import fraud_risk as fr

        # Pure time-of-day ML outlier on small Rs 500 donation with zero corroborating signals is mitigated
        res = fr.assess_donation_risk(
            amount=500.0, currency="INR", frequency_1h=0, ml_is_suspicious=True, ml_score=-0.58,
            payment_failures_1h=0, account_changes_30m=0, campaign_changes_1h=0, verified_dispute_count=0,
        )
        self.assertFalse(res["is_suspicious"])
        self.assertTrue(res["false_positive_mitigated"])
        self.assertEqual(res["risk_level"], "Low")
        self.assertEqual(res["reason_codes"], [])

    def test_suspicious_patterns_flagged_with_reason_codes_without_auto_blocking_account(self):
        import fraud_risk as fr

        res = fr.assess_donation_risk(
            amount=300000.0, currency="INR", frequency_1h=5, ml_is_suspicious=True, ml_score=-0.67,
            payment_failures_1h=3, account_changes_30m=3, campaign_changes_1h=3, verified_dispute_count=1,
        )
        self.assertTrue(res["is_suspicious"])
        self.assertEqual(res["risk_level"], "High")
        self.assertIsNotNone(res["flagged_at"])
        for code in (
            "UNUSUAL_DONATION_AMOUNT",
            "UNUSUAL_DONATION_FREQUENCY",
            "REPEATED_PAYMENT_FAILURES",
            "RAPID_ACCOUNT_CHANGES",
            "RAPID_CAMPAIGN_CHANGES",
            "VERIFIED_PAYMENT_DISPUTE",
            "ML_ANOMALY_PATTERN",
        ):
            self.assertIn(code, res["reason_codes"])

        # Legacy USD amounts convert explicitly when checking INR threshold (e.g. $6,500 USD -> Rs 5,52,500 >= Rs 2,50,000)
        res_usd = fr.assess_donation_risk(amount=6500.0, currency="USD", frequency_1h=0)
        self.assertIn("UNUSUAL_DONATION_AMOUNT", res_usd["reason_codes"])

        # Rapid account changes tracked without logging passwords or profile PII
        with self.client.session_transaction() as sess:
            sess["user_id"] = 8
            sess["is_admin"] = False
        with patch("routes.auth.query_db", return_value=None) as mock_auth_q, \
             patch("fraud_risk.query_db", side_effect=[101, {"cnt": 3}, 102, [{"id": 1}], None]) as mock_fr_q:
            prof_res = self.client.put("/api/auth/profile", json={
                "full_name": "Alice Tester", "phone": "555-0100",
                "street_address": "123 Secret Ln", "city": "Tumkur", "country": "India", "bio": "Private bio",
            })
        self.assertEqual(prof_res.status_code, 200)
        fr_serialized = str(mock_fr_q.call_args_list)
        self.assertIn("RAPID_ACCOUNT_CHANGES", fr_serialized)
        for sensitive in ("555-0100", "123 Secret Ln", "Private bio"):
            self.assertNotIn(sensitive, fr_serialized)

        # Rapid campaign changes flagged for review without rejecting submission
        with patch("routes.campaigns.query_db", side_effect=[{"profile_complete": 1, "is_admin": 0}, 55]), \
             patch("fraud_risk.query_db", side_effect=[201, {"cnt": 3}, None, 202, [{"id": 1}], None]) as mock_camp_q:
            camp_res = self.client.post("/api/campaigns", json={
                "title": "Rapid Solar Project", "description": "Valid project description text.", "goal_amount": 2000,
            })
        self.assertEqual(camp_res.status_code, 201)
        self.assertTrue(camp_res.get_json()["risk_flagged"])
        self.assertIn("RAPID_CAMPAIGN_CHANGES", str(mock_camp_q.call_args_list))

        # Verified high-INR donation exceeding thresholds returns 201 for routine review (not rejected/locked)
        active_campaign = {"id": 1, "title": "Solar Kit", "creator_id": 2, "status": "approved", "is_active": 1, "goal_amount": 500000.0, "current_amount": 1000.0, "currency": "INR"}
        updated_campaign = dict(active_campaign, current_amount=301000.0)
        pending_ptx = {"id": 81, "user_id": 8, "campaign_id": 1, "donation_id": None, "payment_method": "netbanking", "amount": 300000.0, "amount_paise": 30000000, "currency": "INR", "provider_order_id": "order_Risk1", "status": "pending"}
        mock_cur = MagicMock()
        mock_cur.fetchone.side_effect = [
            pending_ptx,
            {"username": "donor1", "profile_complete": 1, "is_admin": 0},
            active_campaign,
            {"freq_1h": 1, "payment_failures_1h": 3, "account_changes_30m": 0, "campaign_changes_1h": 0, "verified_disputes": 0, "campaign_donation_count": 0, "campaign_avg_amount": 0.0},
            updated_campaign,
        ]
        mock_cur.fetchall.return_value = [{"id": 1}]
        mock_cur.lastrowid = 88
        mock_conn = MagicMock()
        mock_conn.cursor.return_value.__enter__.return_value = mock_cur
        secret = "test-mock-key-only-000"
        sig = hmac.new(secret.encode("utf-8"), b"order_Risk1|pay_Risk1", hashlib.sha256).hexdigest()
        provider_pay = {"id": "pay_Risk1", "order_id": "order_Risk1", "status": "captured", "amount": 30000000, "currency": "INR", "method": "netbanking"}
        with self.client.session_transaction() as sess:
            sess["user_id"] = 8
        with patch("config.Config.RAZORPAY_KEY_ID", "rzp_test_dummy_id_000"), \
             patch("config.Config.RAZORPAY_KEY_SECRET", secret), \
             patch("config.Config.RAZORPAY_VERIFY_PROVIDER_API", True), \
             patch("routes.payments.pg.fetch_provider_payment", return_value=provider_pay), \
             patch("routes.payments.get_db", return_value=mock_conn):
            don_res = self.client.post("/api/campaigns/1/donate", json={
                "razorpay_order_id": "order_Risk1",
                "razorpay_payment_id": "pay_Risk1",
                "razorpay_signature": sig,
            })
        self.assertEqual(don_res.status_code, 201)
        don_body = don_res.get_json()
        self.assertIn("standard verification review", don_body["message"].lower())
        self.assertIn("UNUSUAL_DONATION_AMOUNT", don_body["reason_codes"])
        self.assertIn("REPEATED_PAYMENT_FAILURES", don_body["reason_codes"])
        self.assertIsNotNone(don_body["flagged_at"])
        sqls = " ".join(c[0][0] for c in mock_cur.execute.call_args_list)
        self.assertNotIn("INSERT INTO login_blocks", sqls)

    def test_payment_provider_webhook_verification_and_dispute_handling(self):
        import json as pyjson
        import time

        payload_obj = {
            "event_id": "evt_dispute_1",
            "event_type": "charge.dispute.created",
            "donation_id": 120,
            "user_id": 5,
            "card_number": "4111111111111111",
            "cvv": "999",
        }
        raw = pyjson.dumps(payload_obj)

        # Missing signature rejected 401
        with patch("config.Config.PAYMENT_WEBHOOK_SECRET", "test-webhook-secret"):
            r_missing = self.client.post("/api/payments/webhook", data=raw, content_type="application/json")
            self.assertEqual(r_missing.status_code, 401)

            # Invalid signature rejected 401
            r_bad = self.client.post("/api/payments/webhook", data=raw, headers={"X-Payment-Signature": "t=9999999999,v1=deadbeef", "Content-Type": "application/json"})
            self.assertEqual(r_bad.status_code, 401)

            # Expired timestamp (> 300s) rejected 401
            old_headers = self._signed_headers(raw, ts=int(time.time()) - 900)
            r_old = self.client.post("/api/payments/webhook", data=raw, headers=old_headers)
            self.assertEqual(r_old.status_code, 401)

            # Valid signature processes dispute without persisting card_number or cvv
            valid_headers = self._signed_headers(raw)
            donation_row = {"id": 120, "donor_id": 5, "amount": 250.0, "risk_reasons": "[]"}
            with patch("routes.payments.query_db", side_effect=[None, donation_row, None, None]) as mock_pq, \
                 patch("fraud_risk.query_db", side_effect=[301, [{"id": 1}], None]) as mock_fq:
                r_ok = self.client.post("/api/payments/webhook", data=raw, headers=valid_headers)
            self.assertEqual(r_ok.status_code, 200)
            self.assertTrue(r_ok.get_json()["verified"])
            self.assertEqual(r_ok.get_json()["payment_currency"], "INR")
            self.assertIn("VERIFIED_PAYMENT_DISPUTE", r_ok.get_json()["reason_codes"])
            all_logged = str(mock_pq.call_args_list) + str(mock_fq.call_args_list)
            self.assertNotIn("4111111111111111", all_logged)
            self.assertNotIn("999", all_logged)

            # Unsupported webhook currency is rejected 400
            bad_cur_raw = pyjson.dumps({"event_id": "evt_eur_1", "event_type": "payment.failed", "user_id": 5, "currency": "EUR"})
            r_eur = self.client.post("/api/payments/webhook", data=bad_cur_raw, headers=self._signed_headers(bad_cur_raw))
            self.assertEqual(r_eur.status_code, 400)

            # Verified payment.failed events trigger REPEATED_PAYMENT_FAILURES on 3rd failure
            fail_raw = pyjson.dumps({"event_id": "evt_fail_3", "event_type": "payment.failed", "user_id": 5, "donation_id": 120})
            fail_headers = self._signed_headers(fail_raw)
            with patch("routes.payments.query_db", side_effect=[None, {"cnt": 3}, None]), \
                 patch("fraud_risk.query_db", side_effect=[401, 402, [{"id": 1}], None]):
                r_fail = self.client.post("/api/payments/webhook", data=fail_raw, headers=fail_headers)
            self.assertEqual(r_fail.status_code, 200)
            self.assertTrue(r_fail.get_json()["flagged_for_review"])
            self.assertIn("REPEATED_PAYMENT_FAILURES", r_fail.get_json()["reason_codes"])

    def test_admin_review_outcomes_clear_false_positive_and_confirm_risk(self):
        with self.client.session_transaction() as sess:
            sess["user_id"] = 1
            sess["is_admin"] = True

        # Clear a flagged false positive donation
        donation_row = {"id": 99, "donor_id": 5, "amount": 5000.0, "campaign_title": "Books", "risk_reasons": '["UNUSUAL_DONATION_AMOUNT"]'}
        with patch("routes.admin.query_db", side_effect=[donation_row, None, None, None]) as mock_q:
            r_clear = self.client.post("/api/admin/donations/99/review", json={"action": "false_positive"})
        self.assertEqual(r_clear.status_code, 200)
        self.assertFalse(r_clear.get_json()["is_suspicious"])
        self.assertEqual(r_clear.get_json()["review_status"], "cleared")
        self.assertIn("cleared", mock_q.call_args_list[2][0][1])

        # Confirm risk on a flagged donation
        with patch("routes.admin.query_db", side_effect=[donation_row, None, None]) as mock_q2:
            r_flag = self.client.post("/api/admin/donations/99/review", json={"action": "confirm"})
        self.assertEqual(r_flag.status_code, 200)
        self.assertTrue(r_flag.get_json()["is_suspicious"])
        self.assertEqual(r_flag.get_json()["review_status"], "confirmed_suspicious")

        # List and clear an account/campaign risk event
        evt_row = {"id": 12, "entity_type": "campaign", "entity_id": 55, "user_id": 8, "event_type": "rapid_campaign_change", "reason_codes": '["RAPID_CAMPAIGN_CHANGES"]', "review_status": "pending_review"}
        with patch("routes.admin.query_db", return_value=[evt_row]):
            r_list = self.client.get("/api/admin/risk-events?status=pending_review")
        self.assertEqual(r_list.status_code, 200)
        self.assertEqual(r_list.get_json()[0]["reason_codes"], ["RAPID_CAMPAIGN_CHANGES"])

        with patch("routes.admin.query_db", side_effect=[evt_row, None, None, None]) as mock_evt_q:
            r_evt_clear = self.client.post("/api/admin/risk-events/12/review", json={"action": "clear"})
        self.assertEqual(r_evt_clear.status_code, 200)
        self.assertEqual(r_evt_clear.get_json()["review_status"], "cleared")
        self.assertTrue(any("UPDATE campaigns SET risk_flagged=FALSE" in c[0][0] for c in mock_evt_q.call_args_list))


class CurrencyInrTests(unittest.TestCase):
    def setUp(self):
        self._orig_mode = Config.PAYMENT_GATEWAY_MODE
        Config.PAYMENT_GATEWAY_MODE = "razorpay"
        self.app = create_app()
        self.app.config["TESTING"] = True
        self.client = self.app.test_client()

    def tearDown(self):
        Config.PAYMENT_GATEWAY_MODE = self._orig_mode

    def test_indian_number_grouping_and_inr_formatting(self):
        self.assertEqual(cur_helper.format_indian_number(500), "500")
        self.assertEqual(cur_helper.format_indian_number(150000), "1,50,000")
        self.assertEqual(cur_helper.format_inr(150000, decimals=0), "₹1,50,000")
        self.assertEqual(cur_helper.format_inr(1234567.5, decimals=2), "₹12,34,567.50")

    def test_legacy_usd_records_preserved_and_explicitly_converted(self):
        # Historical USD campaign preserves goal/current in USD and exposes converted INR amounts
        legacy_campaign = {
            "id": 1, "title": "Legacy USD Campaign", "description": "Original USD campaign record.",
            "goal_amount": 6000.0, "current_amount": 100.0, "currency": "USD",
            "creator_id": 2, "creator_name": "bob", "status": "approved", "is_active": 1,
            "donation_count": 1, "created_at": datetime.now().isoformat(),
        }
        legacy_donations = [
            {"id": 1, "amount": 100.0, "currency": "USD", "donated_at": datetime.now(), "tx_hash": "", "is_suspicious": 0, "donor_name": "alice"}
        ]
        with patch("routes.campaigns.query_db", side_effect=[legacy_campaign, legacy_donations]):
            res = self.client.get("/api/campaigns/1")
        self.assertEqual(res.status_code, 200)
        camp_body = res.get_json()["campaign"]
        self.assertEqual(camp_body["currency"], "USD")
        self.assertEqual(camp_body["goal_amount"], 6000.0)
        self.assertEqual(camp_body["goal_amount_inr"], round(6000.0 * Config.USD_TO_INR_RATE, 2))
        self.assertEqual(camp_body["current_amount"], 100.0)
        self.assertEqual(camp_body["current_amount_inr"], round(100.0 * Config.USD_TO_INR_RATE, 2))
        don_body = res.get_json()["donations"][0]
        self.assertEqual(don_body["currency"], "USD")
        self.assertEqual(don_body["amount"], 100.0)
        self.assertEqual(don_body["amount_inr"], round(100.0 * Config.USD_TO_INR_RATE, 2))

        # Historical USD donation in /api/donations/mine preserves original USD and computes INR equivalent
        with self.client.session_transaction() as sess:
            sess["user_id"] = 5
            sess["is_admin"] = False
        mine_row = {
            "id": 7, "amount": 250.0, "currency": "USD", "campaign_id": 1,
            "campaign_title": "Legacy USD Campaign", "is_suspicious": 0,
            "anomaly_score": -0.42, "risk_reasons": "[]", "donated_at": datetime.now(),
        }
        with patch("routes.donations.query_db", return_value=[mine_row]):
            mine_res = self.client.get("/api/donations/mine")
        self.assertEqual(mine_res.status_code, 200)
        mine_item = mine_res.get_json()[0]
        self.assertEqual(mine_item["currency"], "USD")
        self.assertEqual(mine_item["amount"], 250.0)
        self.assertEqual(mine_item["amount_inr"], round(250.0 * Config.USD_TO_INR_RATE, 2))

    def test_inr_donation_to_legacy_usd_campaign_converts_credit_and_ml_score_explicitly(self):
        with self.client.session_transaction() as sess:
            sess["user_id"] = 5
            sess["is_admin"] = False

        legacy_usd_campaign = {
            "id": 1, "title": "Legacy USD Project", "creator_id": 2,
            "status": "approved", "is_active": 1,
            "goal_amount": 6000.0, "current_amount": 100.0, "currency": "USD",
        }
        updated_campaign = dict(legacy_usd_campaign, current_amount=200.0)
        pending_ptx = {
            "id": 91, "user_id": 5, "campaign_id": 1, "donation_id": None,
            "payment_method": "upi", "amount": 8500.0, "amount_paise": 850000,
            "currency": "INR", "provider_order_id": "order_UsdCamp1", "status": "pending",
        }
        mock_cur = MagicMock()
        mock_cur.fetchone.side_effect = [
            pending_ptx,
            {"username": "donor1", "profile_complete": 1, "is_admin": 0},
            legacy_usd_campaign,
            {"freq_1h": 0, "payment_failures_1h": 0, "account_changes_30m": 0, "campaign_changes_1h": 0, "verified_disputes": 0, "campaign_donation_count": 1, "campaign_avg_amount": 8500.0},
            updated_campaign,
        ]
        mock_cur.lastrowid = 101
        mock_conn = MagicMock()
        mock_conn.cursor.return_value.__enter__.return_value = mock_cur

        # Verified Rs 8,500 INR payment (= $100 USD at rate 85) passes $100 to ML model and credits 100.0 USD to campaign
        secret = "test-mock-key-only-000"
        sig = hmac.new(secret.encode("utf-8"), b"order_UsdCamp1|pay_UsdCamp1", hashlib.sha256).hexdigest()
        provider_pay = {"id": "pay_UsdCamp1", "order_id": "order_UsdCamp1", "status": "captured", "amount": 850000, "currency": "INR", "method": "upi"}
        with patch("config.Config.RAZORPAY_KEY_ID", "rzp_test_dummy_id_000"), \
             patch("config.Config.RAZORPAY_KEY_SECRET", secret), \
             patch("config.Config.RAZORPAY_VERIFY_PROVIDER_API", True), \
             patch("routes.payments.pg.fetch_provider_payment", return_value=provider_pay), \
             patch("routes.payments.get_db", return_value=mock_conn), \
             patch("routes.payments.detector.predict", return_value=(False, -0.43)) as mock_predict:
            res = self.client.post("/api/payments/verify", json={
                "razorpay_order_id": "order_UsdCamp1",
                "razorpay_payment_id": "pay_UsdCamp1",
                "razorpay_signature": sig,
            })
        self.assertEqual(res.status_code, 201)
        body = res.get_json()
        self.assertEqual(body["amount"], 8500.0)
        self.assertEqual(body["currency"], "INR")
        self.assertEqual(body["campaign_currency"], "USD")
        self.assertAlmostEqual(mock_predict.call_args[0][0], 100.0, places=2)
        update_calls = [c for c in mock_cur.execute.call_args_list if "UPDATE campaigns SET current_amount" in c[0][0]]
        self.assertEqual(update_calls[0][0][1][0], 100.0)

        # Explicitly rejects non-INR payment orders while preserving INR default
        res_bad_cur = self.client.post("/api/payments/create-order", json={"campaign_id": 1, "amount": 500, "currency": "USD"})
        self.assertEqual(res_bad_cur.status_code, 400)

    def test_schema_migration_preserves_legacy_usd_before_setting_inr_default(self):
        mock_cur = MagicMock()
        mock_cur.fetchone.return_value = None  # column doesn't exist yet
        mock_conn = MagicMock()
        mock_conn.cursor.return_value.__enter__.return_value = mock_cur

        orig_verified = cur_helper._CURRENCY_SCHEMA_VERIFIED
        cur_helper._CURRENCY_SCHEMA_VERIFIED = False
        try:
            with patch("currency.get_db", return_value=mock_conn):
                cur_helper.ensure_currency_schema()
        finally:
            cur_helper._CURRENCY_SCHEMA_VERIFIED = orig_verified

        ddls = [c[0][0] for c in mock_cur.execute.call_args_list if "ALTER TABLE" in c[0][0]]
        self.assertEqual(len(ddls), 4)
        self.assertIn("ADD COLUMN currency VARCHAR(3) NOT NULL DEFAULT 'USD'", ddls[0])
        self.assertIn("MODIFY COLUMN currency VARCHAR(3) NOT NULL DEFAULT 'INR'", ddls[1])
        self.assertIn("ADD COLUMN currency VARCHAR(3) NOT NULL DEFAULT 'USD'", ddls[2])
        self.assertIn("MODIFY COLUMN currency VARCHAR(3) NOT NULL DEFAULT 'INR'", ddls[3])


class RazorpayGatewayTests(unittest.TestCase):
    def setUp(self):
        self._orig_mode = Config.PAYMENT_GATEWAY_MODE
        Config.PAYMENT_GATEWAY_MODE = "razorpay"
        self.app = create_app()
        self.app.config["TESTING"] = True
        self.client = self.app.test_client()
        self.key_id = "rzp_test_999888777"
        self.key_secret = "rzp_secret_unit_test_key"
        self.webhook_secret = "rzp_webhook_unit_secret"

    def tearDown(self):
        Config.PAYMENT_GATEWAY_MODE = self._orig_mode

    def _checkout_sig(self, order_id, payment_id, secret=None):
        sec = secret or self.key_secret
        return hmac.new(sec.encode("utf-8"), f"{order_id}|{payment_id}".encode("utf-8"), hashlib.sha256).hexdigest()

    def _webhook_sig(self, raw_body, secret=None):
        sec = secret or self.webhook_secret
        data = raw_body if isinstance(raw_body, bytes) else raw_body.encode("utf-8")
        return hmac.new(sec.encode("utf-8"), data, hashlib.sha256).hexdigest()

    def test_config_missing_credentials_and_secret_non_exposure(self):
        with patch("config.Config.RAZORPAY_KEY_ID", "rzp_test_YOUR_KEY_ID"), \
             patch("config.Config.RAZORPAY_KEY_SECRET", "YOUR_RAZORPAY_KEY_SECRET"), \
             patch("config.Config.RAZORPAY_WEBHOOK_SECRET", "YOUR_RAZORPAY_WEBHOOK_SECRET"):
            cfg = self.client.get("/api/payments/config")
            self.assertEqual(cfg.status_code, 200)
            body = cfg.get_json()
            self.assertFalse(body["configured"])
            self.assertIsNone(body["key_id"])
            self.assertIn("RAZORPAY_KEY_ID", body["missing_credentials"])
            self.assertIn("RAZORPAY_KEY_SECRET", body["missing_credentials"])
            self.assertIn("not configured", body["configuration_message"].lower())
            self.assertEqual({m["id"] for m in body["supported_methods"]}, {"upi", "card", "netbanking", "wallet"})

            with self.client.session_transaction() as sess:
                sess["user_id"] = 5
            res_order = self.client.post("/api/payments/create-order", json={"campaign_id": 1, "amount": 500, "payment_method": "upi"})
            self.assertEqual(res_order.status_code, 503)
            self.assertEqual(res_order.get_json()["code"], "gateway_not_configured")

        with patch("config.Config.RAZORPAY_KEY_ID", self.key_id), \
             patch("config.Config.RAZORPAY_KEY_SECRET", self.key_secret), \
             patch("config.Config.RAZORPAY_WEBHOOK_SECRET", self.webhook_secret):
            cfg_ok = self.client.get("/api/payments/config")
            self.assertEqual(cfg_ok.status_code, 200)
            ok_text = cfg_ok.get_data(as_text=True)
            self.assertTrue(cfg_ok.get_json()["configured"])
            self.assertEqual(cfg_ok.get_json()["key_id"], self.key_id)
            self.assertNotIn(self.key_secret, ok_text)
            self.assertNotIn(self.webhook_secret, ok_text)

    def test_create_order_inr_paise_and_rejects_sensitive_or_unsupported_inputs(self):
        with self.client.session_transaction() as sess:
            sess["user_id"] = 5

        donor = {"username": "alice", "email": "alice@example.com", "full_name": "Alice", "profile_complete": 1, "is_admin": 0}
        campaign = {"id": 1, "title": "Clean Water", "status": "approved", "is_active": 1, "goal_amount": 50000.0, "current_amount": 1000.0, "currency": "INR"}

        with patch("config.Config.RAZORPAY_KEY_ID", self.key_id), \
             patch("config.Config.RAZORPAY_KEY_SECRET", self.key_secret):
            # Reject raw card/CVV submission cleanly before any DB/provider work
            r_card = self.client.post("/api/payments/create-order", json={
                "campaign_id": 1, "amount": 500, "payment_method": "card",
                "card_number": "4111111111111111", "cvv": "999",
            })
            self.assertEqual(r_card.status_code, 400)
            self.assertEqual(r_card.get_json()["code"], "sensitive_payment_data_rejected")

            # Reject unsupported payment method
            r_bad_method = self.client.post("/api/payments/create-order", json={"campaign_id": 1, "amount": 500, "payment_method": "crypto"})
            self.assertEqual(r_bad_method.status_code, 400)

            # Successful server-side order creation in paise (1500.50 INR -> 150050 paise)
            with patch("routes.payments.query_db", side_effect=[donor, campaign, 301]) as mock_q, \
                 patch("routes.payments.pg.create_provider_order", return_value={"id": "order_RzpPaise1", "amount": 150050, "currency": "INR", "status": "created"}) as mock_create:
                r_ok = self.client.post("/api/payments/create-order", json={
                    "campaign_id": 1, "amount": 1500.50, "payment_method": "netbanking", "currency": "INR",
                })
            self.assertEqual(r_ok.status_code, 201)
            body = r_ok.get_json()
            self.assertEqual(body["payment_id"], 301)
            self.assertEqual(body["order_id"], "order_RzpPaise1")
            self.assertEqual(body["amount_paise"], 150050)
            self.assertEqual(body["currency"], "INR")
            self.assertEqual(body["payment_method"], "netbanking")
            self.assertEqual(body["status"], "pending")
            self.assertEqual(body["key_id"], self.key_id)
            self.assertNotIn(self.key_secret, r_ok.get_data(as_text=True))
            mock_create.assert_called_once()
            # Ensure pending order insert only, never crediting campaigns directly
            sqls = " ".join(c[0][0] for c in mock_q.call_args_list)
            self.assertIn("INSERT INTO payment_transactions", sqls)
            self.assertNotIn("UPDATE campaigns", sqls)

    def test_verify_rejects_forged_signatures_handles_pending_and_prevents_double_credit(self):
        with self.client.session_transaction() as sess:
            sess["user_id"] = 5

        with patch("config.Config.RAZORPAY_KEY_ID", self.key_id), \
             patch("config.Config.RAZORPAY_KEY_SECRET", self.key_secret):
            # Browser forgery claiming status=paid with invalid signature -> 401
            r_bad_sig = self.client.post("/api/payments/verify", json={
                "razorpay_order_id": "order_Forged",
                "razorpay_payment_id": "pay_Forged",
                "razorpay_signature": "deadbeef" * 8,
                "status": "paid",
                "amount": 1,
            })
            self.assertEqual(r_bad_sig.status_code, 401)
            self.assertFalse(r_bad_sig.get_json()["verified"])

            # Authorized order that is still pending bank confirmation -> 202 pending
            valid_sig = self._checkout_sig("order_Pend1", "pay_Pend1")
            with patch("config.Config.RAZORPAY_VERIFY_PROVIDER_API", True), \
                 patch("routes.payments.pg.fetch_provider_payment", return_value={"id": "pay_Pend1", "order_id": "order_Pend1", "status": "pending", "amount": 50000, "currency": "INR"}):
                r_pend = self.client.post("/api/payments/verify", json={
                    "razorpay_order_id": "order_Pend1",
                    "razorpay_payment_id": "pay_Pend1",
                    "razorpay_signature": valid_sig,
                })
            self.assertEqual(r_pend.status_code, 202)
            self.assertEqual(r_pend.get_json()["status"], "pending")

            # Authorized status automatically captures and credits once; duplicate verify call is idempotent
            active_camp = {"id": 1, "title": "Solar", "creator_id": 2, "status": "approved", "is_active": 1, "goal_amount": 50000.0, "current_amount": 1000.0, "currency": "INR"}
            updated_camp = dict(active_camp, current_amount=1500.0)
            ptx_pending = {"id": 40, "user_id": 5, "campaign_id": 1, "donation_id": None, "payment_method": "wallet", "amount": 500.0, "amount_paise": 50000, "currency": "INR", "provider_order_id": "order_Auth1", "status": "pending"}
            mock_cur = MagicMock()
            mock_cur.fetchone.side_effect = [
                ptx_pending,
                {"username": "alice", "profile_complete": 1, "is_admin": 0},
                active_camp,
                {"freq_1h": 0, "payment_failures_1h": 0, "account_changes_30m": 0, "campaign_changes_1h": 0, "verified_disputes": 0, "campaign_donation_count": 0, "campaign_avg_amount": 0.0},
                updated_camp,
            ]
            mock_cur.lastrowid = 200
            mock_conn = MagicMock()
            mock_conn.cursor.return_value.__enter__.return_value = mock_cur

            auth_sig = self._checkout_sig("order_Auth1", "pay_Auth1")
            with patch("config.Config.RAZORPAY_VERIFY_PROVIDER_API", True), \
                 patch("routes.payments.pg.fetch_provider_payment", return_value={"id": "pay_Auth1", "order_id": "order_Auth1", "status": "authorized", "amount": 50000, "currency": "INR", "method": "wallet"}), \
                 patch("routes.payments.pg.capture_provider_payment", return_value={"id": "pay_Auth1", "status": "captured"}) as mock_cap, \
                 patch("routes.payments.get_db", return_value=mock_conn), \
                 patch("routes.payments.detector.predict", return_value=(False, -0.4)):
                r_cap = self.client.post("/api/payments/verify", json={
                    "razorpay_order_id": "order_Auth1",
                    "razorpay_payment_id": "pay_Auth1",
                    "razorpay_signature": auth_sig,
                })
            self.assertEqual(r_cap.status_code, 201)
            mock_cap.assert_called_once_with("pay_Auth1", 50000, "INR")

            # Duplicate verify returns already_verified=True without crediting campaign again
            ptx_paid = dict(ptx_pending, status="paid", donation_id=200, provider_payment_id="pay_Auth1")
            mock_cur_dup = MagicMock()
            mock_cur_dup.fetchone.side_effect = [ptx_paid, {"id": 200, "is_suspicious": 0, "anomaly_score": -0.4, "risk_level": "Low", "risk_reasons": "[]", "review_status": "none", "tx_hash": ""}, updated_camp]
            mock_conn_dup = MagicMock()
            mock_conn_dup.cursor.return_value.__enter__.return_value = mock_cur_dup
            with patch("config.Config.RAZORPAY_VERIFY_PROVIDER_API", True), \
                 patch("routes.payments.pg.fetch_provider_payment", return_value={"id": "pay_Auth1", "order_id": "order_Auth1", "status": "captured", "amount": 50000, "currency": "INR", "method": "wallet"}), \
                 patch("routes.payments.get_db", return_value=mock_conn_dup):
                r_dup = self.client.post("/api/payments/verify", json={
                    "razorpay_order_id": "order_Auth1",
                    "razorpay_payment_id": "pay_Auth1",
                    "razorpay_signature": auth_sig,
                })
            self.assertEqual(r_dup.status_code, 200)
            self.assertTrue(r_dup.get_json()["already_verified"])
            self.assertFalse(any("UPDATE campaigns" in c[0][0] for c in mock_cur_dup.execute.call_args_list))

    def test_cancel_failure_and_sync_lifecycle(self):
        with self.client.session_transaction() as sess:
            sess["user_id"] = 5

        # Cancel pending order
        mock_cur = MagicMock()
        mock_cur.fetchone.return_value = {"id": 50, "user_id": 5, "status": "pending", "provider_order_id": "order_Canc1"}
        mock_conn = MagicMock()
        mock_conn.cursor.return_value.__enter__.return_value = mock_cur
        with patch("routes.payments.get_db", return_value=mock_conn):
            r_cancel = self.client.post("/api/payments/cancel", json={"order_id": "order_Canc1"})
        self.assertEqual(r_cancel.status_code, 200)
        self.assertEqual(r_cancel.get_json()["status"], "cancelled")

        # Cannot cancel already paid order
        mock_cur_paid = MagicMock()
        mock_cur_paid.fetchone.return_value = {"id": 50, "user_id": 5, "status": "paid", "provider_order_id": "order_Paid1"}
        mock_conn_paid = MagicMock()
        mock_conn_paid.cursor.return_value.__enter__.return_value = mock_cur_paid
        with patch("routes.payments.get_db", return_value=mock_conn_paid):
            r_paid_cancel = self.client.post("/api/payments/cancel", json={"order_id": "order_Paid1"})
        self.assertEqual(r_paid_cancel.status_code, 409)

        # Checkout failure transitions order to failed, redacts long numeric strings, never stores card/CVV
        mock_cur_fail = MagicMock()
        mock_cur_fail.fetchone.side_effect = [
            {"id": 51, "user_id": 5, "status": "pending", "provider_order_id": "order_Fail1"},
            {"cnt": 1},
        ]
        mock_conn_fail = MagicMock()
        mock_conn_fail.cursor.return_value.__enter__.return_value = mock_cur_fail
        with patch("routes.payments.get_db", return_value=mock_conn_fail), \
             patch("fraud_risk.query_db", return_value=901):
            r_fail = self.client.post("/api/payments/failure", json={
                "order_id": "order_Fail1",
                "razorpay_payment_id": "pay_Fail1",
                "description": "Bank declined card 4111111111111111 due to insufficient funds",
            })
        self.assertEqual(r_fail.status_code, 200)
        self.assertEqual(r_fail.get_json()["status"], "failed")
        self.assertNotIn("4111111111111111", r_fail.get_json()["failure_reason"])

        # Syncing a pending order checks provider and finalizes captured payment
        active_camp = {"id": 1, "title": "Solar", "creator_id": 2, "status": "approved", "is_active": 1, "goal_amount": 50000.0, "current_amount": 1000.0, "currency": "INR"}
        updated_camp = dict(active_camp, current_amount=1500.0)
        ptx_row = {"id": 52, "user_id": 5, "campaign_id": 1, "donation_id": None, "payment_method": "upi", "amount": 500.0, "amount_paise": 50000, "currency": "INR", "provider_order_id": "order_Sync1", "status": "pending"}
        mock_cur_sync = MagicMock()
        mock_cur_sync.fetchone.side_effect = [
            ptx_row,
            {"username": "alice", "profile_complete": 1, "is_admin": 0},
            active_camp,
            {"freq_1h": 0, "payment_failures_1h": 0, "account_changes_30m": 0, "campaign_changes_1h": 0, "verified_disputes": 0, "campaign_donation_count": 0, "campaign_avg_amount": 0.0},
            updated_camp,
        ]
        mock_cur_sync.lastrowid = 205
        mock_conn_sync = MagicMock()
        mock_conn_sync.cursor.return_value.__enter__.return_value = mock_cur_sync
        with patch("routes.payments.query_db", side_effect=[ptx_row, None]), \
             patch("routes.payments.pg.fetch_order_payments", return_value={"items": [{"id": "pay_Sync1", "status": "captured", "amount": 50000, "currency": "INR", "method": "upi"}]}), \
             patch("routes.payments.get_db", return_value=mock_conn_sync), \
             patch("routes.payments.detector.predict", return_value=(False, -0.4)):
            r_sync = self.client.post("/api/payments/52/sync")
        self.assertEqual(r_sync.status_code, 201)
        self.assertEqual(r_sync.get_json()["payment_status"], "paid")

    def test_razorpay_webhooks_capture_fail_and_refund_lifecycle(self):
        import json as pyjson

        # Invalid X-Razorpay-Signature is rejected 401
        cap_payload = pyjson.dumps({
            "event": "payment.captured",
            "payload": {
                "payment": {
                    "entity": {
                        "id": "pay_Wh1", "order_id": "order_Wh1", "amount": 850000,
                        "currency": "INR", "method": "upi", "status": "captured",
                        "notes": {"user_id": "5", "campaign_id": "1"},
                    }
                }
            },
        })
        with patch("config.Config.RAZORPAY_WEBHOOK_SECRET", self.webhook_secret):
            r_bad_wh = self.client.post("/api/payments/webhook", data=cap_payload, headers={"X-Razorpay-Signature": "forged", "Content-Type": "application/json"})
            self.assertEqual(r_bad_wh.status_code, 401)

            # Valid X-Razorpay-Signature payment.captured finalizes pending order (even on legacy USD campaign)
            legacy_camp = {"id": 1, "title": "Legacy Camp", "creator_id": 2, "status": "approved", "is_active": 1, "goal_amount": 6000.0, "current_amount": 100.0, "currency": "USD"}
            updated_camp = dict(legacy_camp, current_amount=200.0)
            ptx_pending = {"id": 60, "user_id": 5, "campaign_id": 1, "donation_id": None, "payment_method": "upi", "amount": 8500.0, "amount_paise": 850000, "currency": "INR", "provider_order_id": "order_Wh1", "status": "pending"}
            mock_cur = MagicMock()
            mock_cur.fetchone.side_effect = [
                ptx_pending,
                {"username": "alice", "profile_complete": 1, "is_admin": 0},
                legacy_camp,
                {"freq_1h": 0, "payment_failures_1h": 0, "account_changes_30m": 0, "campaign_changes_1h": 0, "verified_disputes": 0, "campaign_donation_count": 0, "campaign_avg_amount": 0.0},
                updated_camp,
            ]
            mock_cur.lastrowid = 210
            mock_conn = MagicMock()
            mock_conn.cursor.return_value.__enter__.return_value = mock_cur

            wh_headers = {"X-Razorpay-Signature": self._webhook_sig(cap_payload), "Content-Type": "application/json"}
            with patch("routes.payments.query_db", side_effect=[None, None]), \
                 patch("routes.payments.get_db", return_value=mock_conn), \
                 patch("routes.payments.detector.predict", return_value=(False, -0.4)), \
                 patch("fraud_risk.query_db", return_value=910):
                r_cap = self.client.post("/api/payments/webhook", data=cap_payload, headers=wh_headers)
            self.assertEqual(r_cap.status_code, 200)
            self.assertEqual(r_cap.get_json()["payment_result"]["donation_id"], 210)
            self.assertEqual(r_cap.get_json()["payment_result"]["campaign_currency"], "USD")

            # Valid X-Razorpay-Signature refund.processed marks paid->refunded and deducts converted USD balance
            refund_payload = pyjson.dumps({
                "event": "refund.processed",
                "payload": {"refund": {"entity": {"id": "rfnd_Wh1", "payment_id": "pay_Wh1", "amount": 850000, "currency": "INR", "notes": {"user_id": "5"}}}},
            })
            ptx_paid = dict(ptx_pending, status="paid", donation_id=210, provider_payment_id="pay_Wh1")
            mock_cur_ref = MagicMock()
            mock_cur_ref.fetchone.side_effect = [
                ptx_paid,
                legacy_camp,
                {"id": 210, "amount": 8500.0, "currency": "INR", "campaign_id": 1},
            ]
            mock_conn_ref = MagicMock()
            mock_conn_ref.cursor.return_value.__enter__.return_value = mock_cur_ref
            ref_headers = {"X-Razorpay-Signature": self._webhook_sig(refund_payload), "Content-Type": "application/json"}
            with patch("routes.payments.query_db", return_value=None), \
                 patch("routes.payments.get_db", return_value=mock_conn_ref), \
                 patch("fraud_risk.query_db", return_value=911):
                r_ref = self.client.post("/api/payments/webhook", data=refund_payload, headers=ref_headers)
            self.assertEqual(r_ref.status_code, 200)
            self.assertTrue(r_ref.get_json()["refunded"])
            self.assertEqual(r_ref.get_json()["status"], "refunded")
            self.assertEqual(r_ref.get_json()["deducted_amount"], 100.0)
            sqls = " ".join(c[0][0] for c in mock_cur_ref.execute.call_args_list)
            self.assertIn("SET payment_status='refunded'", sqls)
            self.assertIn("GREATEST(0, current_amount - %s)", sqls)

            # Admin initiated refund triggers provider refund API and updates DB
            with self.client.session_transaction() as sess:
                sess["user_id"] = 1
                sess["is_admin"] = True
            mock_cur_adm = MagicMock()
            mock_cur_adm.fetchone.side_effect = [
                ptx_paid,
                {"id": 1, "title": "Solar", "creator_id": 2, "currency": "INR"},
                {"id": 210, "amount": 8500.0, "currency": "INR", "campaign_id": 1},
            ]
            mock_conn_adm = MagicMock()
            mock_conn_adm.cursor.return_value.__enter__.return_value = mock_cur_adm
            with patch("routes.admin.query_db", return_value=ptx_paid), \
                 patch("routes.admin.pg.refund_provider_payment", return_value={"id": "rfnd_Adm1", "status": "processed"}) as mock_ref_api, \
                 patch("routes.payments.get_db", return_value=mock_conn_adm), \
                 patch("fraud_risk.query_db", return_value=912):
                r_adm_ref = self.client.post("/api/admin/payments/60/refund", json={"reason": "Donor requested"})
            self.assertEqual(r_adm_ref.status_code, 200)
            self.assertEqual(r_adm_ref.get_json()["refund_id"], "rfnd_Adm1")
            mock_ref_api.assert_called_once()


class SandboxGatewayTests(unittest.TestCase):
    def setUp(self):
        self._orig_mode = Config.PAYMENT_GATEWAY_MODE
        self._orig_secret = Config.SANDBOX_PAYMENT_SECRET
        Config.PAYMENT_GATEWAY_MODE = "sandbox"
        Config.SANDBOX_PAYMENT_SECRET = "sandbox-unit-test-hmac-key"
        self.app = create_app()
        self.app.config["TESTING"] = True
        self.client = self.app.test_client()

    def tearDown(self):
        Config.PAYMENT_GATEWAY_MODE = self._orig_mode
        Config.SANDBOX_PAYMENT_SECRET = self._orig_secret

    def test_sandbox_requires_opt_in_and_non_placeholder_secret(self):
        # Cannot silently run sandbox if production disables DEBUG & ALLOW_SANDBOX_IN_PRODUCTION
        with patch("config.Config.DEBUG", False), \
             patch("config.Config.ALLOW_SANDBOX_IN_PRODUCTION", False):
            self.app.config["TESTING"] = False
            try:
                self.assertFalse(pg.is_sandbox_mode())
            finally:
                self.app.config["TESTING"] = True

        # Placeholder SANDBOX_PAYMENT_SECRET disables sandbox and rejects order creation cleanly
        with patch("config.Config.SANDBOX_PAYMENT_SECRET", "replace-with-local-sandbox-secret"):
            cfg = self.client.get("/api/payments/config")
            self.assertEqual(cfg.status_code, 200)
            self.assertFalse(cfg.get_json()["configured"])
            self.assertIn("SANDBOX_PAYMENT_SECRET", cfg.get_json()["missing_credentials"])

        # Configured sandbox reports sandbox=True without leaking SANDBOX_PAYMENT_SECRET
        cfg_ok = self.client.get("/api/payments/config")
        self.assertEqual(cfg_ok.status_code, 200)
        body = cfg_ok.get_json()
        self.assertTrue(body["configured"])
        self.assertTrue(body["sandbox"])
        self.assertEqual(body["provider"], "sandbox")
        self.assertNotIn(Config.SANDBOX_PAYMENT_SECRET, cfg_ok.get_data(as_text=True))

    def test_sandbox_end_to_end_order_simulation_hmac_verify_and_refund(self):
        with self.client.session_transaction() as sess:
            sess["user_id"] = 5

        donor = {"username": "alice", "email": "alice@example.com", "full_name": "Alice", "profile_complete": 1, "is_admin": 0}
        campaign = {"id": 1, "title": "Solar Grid", "creator_id": 2, "status": "approved", "is_active": 1, "goal_amount": 50000.0, "current_amount": 1000.0, "currency": "INR"}

        # 1) Create order in sandbox mode (no external HTTP calls, INR paise)
        with patch("routes.payments.query_db", side_effect=[donor, campaign, 401]), \
             patch("payment_gateway.query_db", return_value=1):
            r_order = self.client.post("/api/payments/create-order", json={
                "campaign_id": 1, "amount": 750, "payment_method": "upi", "currency": "INR",
            })
        self.assertEqual(r_order.status_code, 201)
        order = r_order.get_json()
        self.assertTrue(order["sandbox"])
        self.assertTrue(order["order_id"].startswith("sbx_order_"))
        self.assertEqual(order["amount_paise"], 75000)

        # 2) Even in sandbox mode, unverified verify call with forged signature is rejected 401
        r_forged = self.client.post("/api/payments/verify", json={
            "razorpay_order_id": order["order_id"],
            "razorpay_payment_id": "sbx_pay_fake",
            "razorpay_signature": "forged_sig",
        })
        self.assertEqual(r_forged.status_code, 401)

        # 3) Server-side sandbox simulate mints valid HMAC signature (rejecting raw card/CVV fields)
        r_card = self.client.post("/api/payments/sandbox/simulate", json={
            "order_id": order["order_id"], "outcome": "captured", "card_number": "4111111111111111", "cvv": "123",
        })
        self.assertEqual(r_card.status_code, 400)

        ptx_pending = {
            "id": 401, "user_id": 5, "campaign_id": 1, "donation_id": None,
            "payment_method": "upi", "amount": 750.0, "amount_paise": 75000,
            "currency": "INR", "provider_order_id": order["order_id"], "status": "pending",
        }
        with patch("routes.payments.query_db", return_value=ptx_pending), \
             patch("payment_gateway.query_db", side_effect=[None, 1]):
            r_sim = self.client.post("/api/payments/sandbox/simulate", json={
                "order_id": order["order_id"], "payment_method": "upi", "outcome": "captured",
            })
        self.assertEqual(r_sim.status_code, 200)
        sim_data = r_sim.get_json()
        self.assertTrue(sim_data["razorpay_payment_id"].startswith("sbx_pay_"))
        self.assertTrue(sim_data["razorpay_signature"])

        # 4) Verify completes payment against sandbox_payments state and credits campaign
        updated_camp = dict(campaign, current_amount=1750.0)
        mock_cur = MagicMock()
        mock_cur.fetchone.side_effect = [
            ptx_pending,
            donor,
            campaign,
            {"freq_1h": 0, "payment_failures_1h": 0, "account_changes_30m": 0, "campaign_changes_1h": 0, "verified_disputes": 0, "campaign_donation_count": 0, "campaign_avg_amount": 0.0},
            updated_camp,
        ]
        mock_cur.lastrowid = 555
        mock_conn = MagicMock()
        mock_conn.cursor.return_value.__enter__.return_value = mock_cur

        sbx_row = {
            "provider_order_id": order["order_id"],
            "provider_payment_id": sim_data["razorpay_payment_id"],
            "status": "captured", "amount_paise": 75000, "currency": "INR", "payment_method": "upi",
        }
        with patch("payment_gateway.query_db", return_value=sbx_row), \
             patch("routes.payments.get_db", return_value=mock_conn), \
             patch("routes.payments.detector.predict", return_value=(False, -0.4)):
            r_ver = self.client.post("/api/payments/verify", json={
                "razorpay_order_id": sim_data["razorpay_order_id"],
                "razorpay_payment_id": sim_data["razorpay_payment_id"],
                "razorpay_signature": sim_data["razorpay_signature"],
            })
        self.assertEqual(r_ver.status_code, 201)
        self.assertEqual(r_ver.get_json()["payment_status"], "paid")
        self.assertEqual(r_ver.get_json()["campaign_current_amount"], 1750.0)

        # 5) Admin refund in sandbox updates sandbox_payments without calling external API
        with self.client.session_transaction() as sess:
            sess["user_id"] = 1
            sess["is_admin"] = True
        ptx_paid = dict(ptx_pending, status="paid", donation_id=555, provider_payment_id=sim_data["razorpay_payment_id"])
        mock_cur_ref = MagicMock()
        mock_cur_ref.fetchone.side_effect = [
            ptx_paid,
            updated_camp,
            {"id": 555, "amount": 750.0, "currency": "INR", "campaign_id": 1},
        ]
        mock_conn_ref = MagicMock()
        mock_conn_ref.cursor.return_value.__enter__.return_value = mock_cur_ref
        with patch("routes.admin.query_db", return_value=ptx_paid), \
             patch("payment_gateway.query_db", return_value=1) as mock_sbx_ref, \
             patch("routes.payments.get_db", return_value=mock_conn_ref), \
             patch("fraud_risk.query_db", return_value=920):
            r_ref = self.client.post("/api/admin/payments/401/refund", json={"reason": "Demo refund"})
        self.assertEqual(r_ref.status_code, 200)
        self.assertTrue(r_ref.get_json()["refund_id"].startswith("sbx_rfnd_"))
        self.assertIn("UPDATE sandbox_payments SET status='refunded'", mock_sbx_ref.call_args[0][0])

    def test_sandbox_simulate_disabled_when_in_razorpay_mode(self):
        with self.client.session_transaction() as sess:
            sess["user_id"] = 5
        with patch("config.Config.PAYMENT_GATEWAY_MODE", "razorpay"):
            r = self.client.post("/api/payments/sandbox/simulate", json={"order_id": "order_1", "outcome": "captured"})
        self.assertEqual(r.status_code, 403)


if __name__ == "__main__":
    unittest.main()
