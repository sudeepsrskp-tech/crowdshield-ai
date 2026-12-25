"""Responsible multi-signal fraud-risk assessment and payment-provider verification.

Privacy & fairness rules:
- Never uses protected personal characteristics or profile PII (name, email, phone,
  address, city, country, bio, demographics) in scoring or stored reason codes.
- Never treats an automated risk score as conclusive proof of fraud; flagged items
  are queued for human review and never permanently lock accounts solely due to a score.
- Never stores passwords, raw card/bank details, or payment tokens.
"""

from datetime import datetime, timedelta
import hashlib
import hmac
import json
import time

from flask import current_app

from config import Config
from db import get_db, query_db
import currency as cur_helper

REASON_CODES = {
    "UNUSUAL_DONATION_AMOUNT": "Unusual donation amount relative to normal thresholds or campaign history",
    "UNUSUAL_DONATION_FREQUENCY": "Unusually high donation frequency in a short window",
    "ML_ANOMALY_PATTERN": "Transaction timing/amount deviated from learned baseline",
    "REPEATED_PAYMENT_FAILURES": "Multiple recent payment failures for this account",
    "RAPID_ACCOUNT_CHANGES": "Multiple rapid account security/profile changes",
    "RAPID_CAMPAIGN_CHANGES": "Multiple rapid campaign edits or submissions",
    "VERIFIED_PAYMENT_DISPUTE": "Verified dispute or chargeback from payment provider",
    "ADMIN_REVIEW_FLAGGED": "Manually flagged during administrator review",
}

SENSITIVE_PAYLOAD_KEYS = frozenset({
    "password", "new_password", "current_password", "password_hash",
    "card", "card_number", "pan", "cvv", "cvc", "expiry", "exp_month", "exp_year",
    "card_pin", "upi_pin", "mpin", "otp", "key_secret", "razorpay_secret",
    "bank_account", "account_number", "routing_number", "iban", "token", "secret",
    "email", "phone", "full_name", "street_address", "address", "city", "country", "bio",
})

_FRAUD_SCHEMA_VERIFIED = False


def ensure_fraud_schema():
    """Idempotently add fraud-risk columns and audit table on live MySQL if missing."""
    global _FRAUD_SCHEMA_VERIFIED
    try:
        if current_app.config.get("TESTING"):
            return
    except RuntimeError:
        pass
    if _FRAUD_SCHEMA_VERIFIED:
        return

    conn = None
    try:
        conn = get_db()
        with conn.cursor() as cur:
            donation_cols = {
                "risk_level": "VARCHAR(20) NOT NULL DEFAULT 'Low' AFTER anomaly_score",
                "risk_reasons": "TEXT NULL AFTER risk_level",
                "review_status": "VARCHAR(30) NOT NULL DEFAULT 'none' AFTER risk_reasons",
                "reviewed_at": "TIMESTAMP NULL AFTER review_status",
                "reviewed_by": "INT NULL AFTER reviewed_at",
            }
            for col, ddl in donation_cols.items():
                cur.execute("SHOW COLUMNS FROM donations LIKE %s", (col,))
                if not cur.fetchone():
                    cur.execute(f"ALTER TABLE donations ADD COLUMN {col} {ddl}")

            campaign_cols = {
                "risk_flagged": "BOOLEAN NOT NULL DEFAULT FALSE AFTER is_active",
                "risk_reasons": "TEXT NULL AFTER risk_flagged",
                "updated_at": "TIMESTAMP NULL ON UPDATE CURRENT_TIMESTAMP AFTER created_at",
            }
            for col, ddl in campaign_cols.items():
                cur.execute("SHOW COLUMNS FROM campaigns LIKE %s", (col,))
                if not cur.fetchone():
                    cur.execute(f"ALTER TABLE campaigns ADD COLUMN {col} {ddl}")

            cur.execute(
                """CREATE TABLE IF NOT EXISTS fraud_risk_events (
                    id                INT AUTO_INCREMENT PRIMARY KEY,
                    entity_type       VARCHAR(30) NOT NULL,
                    entity_id         INT NOT NULL,
                    user_id           INT NULL,
                    event_type        VARCHAR(40) NOT NULL,
                    risk_score        FLOAT NULL,
                    risk_level        VARCHAR(20) NOT NULL DEFAULT 'Low',
                    reason_codes      TEXT NULL,
                    review_status     VARCHAR(30) NOT NULL DEFAULT 'pending_review',
                    provider_event_id VARCHAR(120) NULL UNIQUE,
                    created_at        TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    reviewed_at       TIMESTAMP NULL,
                    reviewed_by       INT NULL,
                    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL
                ) ENGINE=InnoDB"""
            )
        conn.commit()
        _FRAUD_SCHEMA_VERIFIED = True
    except Exception:
        if conn:
            conn.rollback()
    finally:
        if conn:
            conn.close()


def serialize_reason_codes(codes):
    """Return a clean JSON string of unique, valid reason codes."""
    seen = []
    for code in codes or []:
        c = str(code or "").strip().upper()
        if c and c not in seen:
            seen.append(c)
    return json.dumps(seen)


def parse_reason_codes(raw):
    """Parse JSON or delimited reason codes safely into a list of strings."""
    if not raw:
        return []
    if isinstance(raw, list):
        return [str(c) for c in raw if c]
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, list):
                return [str(c) for c in parsed if c]
        except ValueError:
            return [s.strip() for s in raw.split(",") if s.strip()]
    return []


def assess_donation_risk(
    *,
    amount,
    currency="INR",
    frequency_1h=0,
    ml_is_suspicious=False,
    ml_score=0.0,
    payment_failures_1h=0,
    account_changes_30m=0,
    campaign_changes_1h=0,
    verified_dispute_count=0,
    campaign_avg_amount=0.0,
    campaign_avg_currency="INR",
    campaign_donation_count=0,
    now=None,
):
    """Evaluate donation risk using strictly behavioral/transactional signals.

    Protected personal characteristics are intentionally excluded. Small normal
    donations that trigger only a time-of-day ML outlier (without corroborate risk
    signals) are mitigated as false positives so legitimate donors aren't wrongly
    flagged just for donating late at night.
    """
    ts = now or datetime.now()
    amount = float(amount)
    currency_code = cur_helper.normalize_currency(currency, Config.DEFAULT_CURRENCY)
    amount_inr = cur_helper.to_inr(amount, currency_code)
    amount_usd = cur_helper.to_usd(amount, currency_code)
    frequency_1h = max(0, int(frequency_1h or 0))
    payment_failures_1h = max(0, int(payment_failures_1h or 0))
    account_changes_30m = max(0, int(account_changes_30m or 0))
    campaign_changes_1h = max(0, int(campaign_changes_1h or 0))
    verified_dispute_count = max(0, int(verified_dispute_count or 0))
    campaign_avg_inr = cur_helper.to_inr(max(0.0, float(campaign_avg_amount or 0.0)), campaign_avg_currency)
    campaign_donation_count = max(0, int(campaign_donation_count or 0))

    reasons = []

    if amount_inr >= Config.FRAUD_HIGH_AMOUNT_THRESHOLD or (
        campaign_donation_count >= 3
        and campaign_avg_inr >= 500.0
        and amount_inr >= max(25_000.0, campaign_avg_inr * 5.0)
    ):
        reasons.append("UNUSUAL_DONATION_AMOUNT")

    if frequency_1h >= Config.FRAUD_FREQUENCY_THRESHOLD:
        reasons.append("UNUSUAL_DONATION_FREQUENCY")

    if payment_failures_1h >= Config.FRAUD_PAYMENT_FAILURES_THRESHOLD:
        reasons.append("REPEATED_PAYMENT_FAILURES")

    if account_changes_30m >= Config.FRAUD_RAPID_CHANGES_THRESHOLD:
        reasons.append("RAPID_ACCOUNT_CHANGES")

    if campaign_changes_1h >= Config.FRAUD_RAPID_CHANGES_THRESHOLD:
        reasons.append("RAPID_CAMPAIGN_CHANGES")

    if verified_dispute_count > 0:
        reasons.append("VERIFIED_PAYMENT_DISPUTE")

    # Corroborate ML score to avoid late-hour false positives on ordinary small donations.
    false_positive_mitigated = False
    if ml_is_suspicious:
        corroborated = (
            bool(reasons)
            or amount_usd >= 1000.0
            or frequency_1h >= 3
            or float(ml_score) <= -0.64
        )
        if corroborated:
            reasons.append("ML_ANOMALY_PATTERN")
        else:
            false_positive_mitigated = True

    is_flagged = len(reasons) > 0
    if not is_flagged:
        risk_level = "Low"
    elif (
        "VERIFIED_PAYMENT_DISPUTE" in reasons
        or len(reasons) >= 2
        or (ml_is_suspicious and float(ml_score) <= -0.64)
        or amount_inr >= Config.FRAUD_HIGH_AMOUNT_THRESHOLD * 3
    ):
        risk_level = "High"
    else:
        risk_level = "Medium"

    return {
        "is_suspicious": is_flagged,
        "risk_level": risk_level,
        "risk_score": float(ml_score),
        "reason_codes": reasons,
        "review_status": "pending_review" if is_flagged else "none",
        "flagged_at": ts.isoformat() if is_flagged else None,
        "false_positive_mitigated": false_positive_mitigated,
    }


def collect_donation_signals(cur, user_id, campaign_id, now):
    """Fetch aggregate non-PII behavioral counts from the DB transaction."""
    one_hour_ago = now - timedelta(hours=1)
    thirty_min_ago = now - timedelta(minutes=30)

    cur.execute(
        """SELECT
             (SELECT COUNT(*) FROM donations WHERE donor_id=%s AND COALESCE(payment_status,'paid')='paid' AND donated_at >= %s) AS freq_1h,
             (SELECT COUNT(*) FROM fraud_risk_events
              WHERE user_id=%s AND event_type='payment_failure' AND created_at >= %s) AS payment_failures_1h,
             (SELECT COUNT(*) FROM fraud_risk_events
              WHERE user_id=%s AND event_type='account_change' AND created_at >= %s) AS account_changes_30m,
             (SELECT COUNT(*) FROM fraud_risk_events
              WHERE entity_type='campaign' AND entity_id=%s AND event_type='campaign_change' AND created_at >= %s) AS campaign_changes_1h,
             (SELECT COUNT(*) FROM fraud_risk_events
              WHERE (user_id=%s OR (entity_type='campaign' AND entity_id=%s))
              AND event_type='payment_dispute' AND review_status != 'cleared') AS verified_disputes,
             (SELECT COUNT(*) FROM donations WHERE campaign_id=%s AND COALESCE(payment_status,'paid')='paid') AS campaign_donation_count,
             (SELECT COALESCE(AVG(CASE WHEN currency='USD' THEN amount * %s ELSE amount END), 0)
              FROM donations WHERE campaign_id=%s AND COALESCE(payment_status,'paid')='paid') AS campaign_avg_amount""",
        (
            user_id, one_hour_ago,
            user_id, one_hour_ago,
            user_id, thirty_min_ago,
            campaign_id, one_hour_ago,
            user_id, campaign_id,
            campaign_id,
            Config.USD_TO_INR_RATE, campaign_id,
        ),
    )
    row = cur.fetchone() or {}
    return {
        "frequency_1h": int(row.get("freq_1h") or 0),
        "payment_failures_1h": int(row.get("payment_failures_1h") or 0),
        "account_changes_30m": int(row.get("account_changes_30m") or 0),
        "campaign_changes_1h": int(row.get("campaign_changes_1h") or 0),
        "verified_dispute_count": int(row.get("verified_disputes") or 0),
        "campaign_donation_count": int(row.get("campaign_donation_count") or 0),
        "campaign_avg_amount": float(row.get("campaign_avg_amount") or 0.0),
    }


def record_risk_event(
    *,
    entity_type,
    entity_id,
    user_id,
    event_type,
    risk_score=None,
    risk_level="Low",
    reason_codes=None,
    review_status="pending_review",
    provider_event_id=None,
    cur=None,
):
    """Persist a non-PII, non-sensitive fraud-risk audit record."""
    reasons_json = serialize_reason_codes(reason_codes)
    sql = """INSERT INTO fraud_risk_events
             (entity_type, entity_id, user_id, event_type, risk_score, risk_level,
              reason_codes, review_status, provider_event_id)
             VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)"""
    params = (
        entity_type, int(entity_id), user_id, event_type,
        risk_score, risk_level, reasons_json, review_status, provider_event_id,
    )
    if cur is not None:
        cur.execute(sql, params)
        return cur.lastrowid
    return query_db(sql, params, commit=True)


def record_account_change_signal(user_id, change_kind, now=None):
    """Track non-PII account change timestamp and flag rapid bursts for review."""
    ts = now or datetime.now()
    record_risk_event(
        entity_type="account",
        entity_id=user_id,
        user_id=user_id,
        event_type="account_change",
        risk_level="Low",
        reason_codes=[change_kind],
        review_status="info",
    )
    thirty_min_ago = ts - timedelta(minutes=30)
    row = query_db(
        """SELECT COUNT(*) AS cnt FROM fraud_risk_events
           WHERE user_id=%s AND event_type='account_change' AND created_at >= %s""",
        (user_id, thirty_min_ago),
        one=True,
    )
    count = int((row or {}).get("cnt") or 0)
    if count >= Config.FRAUD_RAPID_CHANGES_THRESHOLD:
        event_id = record_risk_event(
            entity_type="account",
            entity_id=user_id,
            user_id=user_id,
            event_type="rapid_account_change",
            risk_level="Medium",
            reason_codes=["RAPID_ACCOUNT_CHANGES"],
            review_status="pending_review",
        )
        notify_admins(
            "Risk Alert: Rapid account changes",
            f"Account #{user_id} recorded {count} security/profile updates within 30 minutes "
            f"(reason: RAPID_ACCOUNT_CHANGES). Queued for review.",
            ntype="warning",
        )
        return True, event_id
    return False, None


def record_campaign_change_signal(user_id, campaign_id, change_kind, now=None):
    """Track campaign create/update velocity and flag rapid changes for admin review."""
    ts = now or datetime.now()
    record_risk_event(
        entity_type="campaign",
        entity_id=campaign_id,
        user_id=user_id,
        event_type="campaign_change",
        risk_level="Low",
        reason_codes=[change_kind],
        review_status="info",
    )
    one_hour_ago = ts - timedelta(hours=1)
    row = query_db(
        """SELECT COUNT(*) AS cnt FROM fraud_risk_events
           WHERE user_id=%s AND event_type='campaign_change' AND created_at >= %s""",
        (user_id, one_hour_ago),
        one=True,
    )
    count = int((row or {}).get("cnt") or 0)
    if count >= Config.FRAUD_RAPID_CHANGES_THRESHOLD:
        reasons = serialize_reason_codes(["RAPID_CAMPAIGN_CHANGES"])
        query_db(
            "UPDATE campaigns SET risk_flagged=TRUE, risk_reasons=%s WHERE id=%s",
            (reasons, campaign_id),
            commit=True,
        )
        event_id = record_risk_event(
            entity_type="campaign",
            entity_id=campaign_id,
            user_id=user_id,
            event_type="rapid_campaign_change",
            risk_level="Medium",
            reason_codes=["RAPID_CAMPAIGN_CHANGES"],
            review_status="pending_review",
        )
        notify_admins(
            "Risk Alert: Rapid campaign modifications",
            f"Campaign #{campaign_id} by User #{user_id} had {count} campaign changes within 1 hour "
            f"(reason: RAPID_CAMPAIGN_CHANGES). Flagged for review.",
            ntype="warning",
        )
        return True, event_id
    return False, None


def notify_admins(title, message, ntype="warning", exclude_user_id=None, cur=None):
    """Send non-sensitive fraud/risk notifications to administrator accounts."""
    if cur is not None:
        cur.execute("SELECT id FROM users WHERE is_admin=TRUE")
        admins = cur.fetchall() or []
        for adm in admins:
            if exclude_user_id and adm["id"] == exclude_user_id:
                continue
            cur.execute(
                "INSERT INTO notifications (user_id, title, message, type) VALUES (%s,%s,%s,%s)",
                (adm["id"], title, message, ntype),
            )
        return

    admins = query_db("SELECT id FROM users WHERE is_admin=TRUE") or []
    for adm in admins:
        if exclude_user_id and adm["id"] == exclude_user_id:
            continue
        query_db(
            "INSERT INTO notifications (user_id, title, message, type) VALUES (%s,%s,%s,%s)",
            (adm["id"], title, message, ntype),
            commit=True,
        )


def verify_webhook_signature(raw_body, signature_header, secret=None, tolerance_seconds=None, now_ts=None):
    """Verify HMAC-SHA256 webhook signature header `t=<unix_ts>,v1=<hex_sig>`.

    Returns (valid: bool, error_message: str | None, status_code: int).
    """
    active_secret = (secret if secret is not None else Config.PAYMENT_WEBHOOK_SECRET) or ""
    if not active_secret:
        return False, "Payment-provider webhook verification is not configured.", 503
    if not signature_header or not isinstance(signature_header, str):
        return False, "Missing payment-provider signature.", 401

    parts = {}
    for item in signature_header.split(","):
        if "=" in item:
            k, v = item.split("=", 1)
            parts[k.strip()] = v.strip()

    raw_ts = parts.get("t")
    sig = parts.get("v1")
    if not raw_ts or not sig:
        return False, "Malformed payment-provider signature.", 401

    try:
        ts = int(raw_ts)
    except ValueError:
        return False, "Invalid signature timestamp.", 401

    tol = int(tolerance_seconds if tolerance_seconds is not None else Config.PAYMENT_WEBHOOK_TOLERANCE_SECONDS)
    current_ts = int(now_ts if now_ts is not None else time.time())
    if abs(current_ts - ts) > tol:
        return False, "Expired payment-provider signature.", 401

    body_bytes = raw_body if isinstance(raw_body, bytes) else str(raw_body).encode("utf-8")
    signed_payload = f"{ts}.".encode("utf-8") + body_bytes
    expected = hmac.new(active_secret.encode("utf-8"), signed_payload, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, sig):
        return False, "Invalid payment-provider signature.", 401

    return True, None, 200
