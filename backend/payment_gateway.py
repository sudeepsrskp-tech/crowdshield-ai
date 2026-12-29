"""Payment gateway integration (INR): supports both real Razorpay Checkout
and a built-in zero-real-money local Sandbox simulator for demos.

Security guarantees:
- Secrets (RAZORPAY_KEY_SECRET, RAZORPAY_WEBHOOK_SECRET, SANDBOX_PAYMENT_SECRET)
  never leave the backend.
- Raw card numbers, CVVs, expiry dates, UPI PINs, and bank account details are
  rejected on arrival and never logged or stored.
- Payment orders and amounts are created server-side in INR paise; browser-supplied
  success claims are never trusted without HMAC-SHA256 signature + provider verification.
- Sandbox simulation is blocked outside local debug/test unless explicitly opted in.
"""

import base64
import hashlib
import hmac
import json
import re
import secrets
import urllib.error
import urllib.request
from flask import current_app

from config import Config
from db import get_db, query_db

RAZORPAY_API_BASE = "https://api.razorpay.com/v1"

SUPPORTED_PAYMENT_METHODS = (
    {
        "id": "upi",
        "label": "UPI (GPay, PhonePe, Paytm, BHIM)",
        "description": "Instant INR transfer via UPI ID or QR inside checkout",
        "supports_inr": True,
    },
    {
        "id": "card",
        "label": "Credit / Debit Card",
        "description": "Visa, Mastercard, RuPay handled securely inside gateway checkout (no raw card fields here)",
        "supports_inr": True,
    },
    {
        "id": "netbanking",
        "label": "Netbanking",
        "description": "Pay via major Indian banks over encrypted bank checkout",
        "supports_inr": True,
    },
    {
        "id": "wallet",
        "label": "Digital Wallets",
        "description": "Pay via supported Indian wallets inside gateway checkout",
        "supports_inr": True,
    },
)

SUPPORTED_METHOD_IDS = frozenset(m["id"] for m in SUPPORTED_PAYMENT_METHODS)

FORBIDDEN_PAYMENT_FIELDS = frozenset({
    "card_number", "pan", "cvv", "cvc", "expiry", "exp_month", "exp_year",
    "card_pin", "upi_pin", "mpin", "otp", "bank_account", "account_number",
    "routing_number", "iban", "key_secret", "webhook_secret",
})

_PLACEHOLDER_MARKERS = (
    "YOUR_KEY_ID",
    "YOUR_RAZORPAY",
    "YOUR_WEBHOOK",
    "REPLACE-WITH",
    "CHANGE-ME",
    "CHANGE_ME",
    "CHANGE-THIS",
    "CHANGE_THIS",
    "DEV-ONLY-INSECURE",
)

_PAYMENT_SCHEMA_VERIFIED = False


class PaymentGatewayError(Exception):
    """Raised when payment credentials are missing or the provider API rejects a request."""

    def __init__(self, message, status_code=502, code="gateway_error"):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


def is_placeholder_secret(value):
    val = str(value or "").strip()
    if not val:
        return True
    upper = val.upper()
    return any(marker in upper for marker in _PLACEHOLDER_MARKERS)


def is_sandbox_mode():
    """Return True only when local zero-real-money sandbox mode is intentionally enabled."""
    mode = (Config.PAYMENT_GATEWAY_MODE or "razorpay").strip().lower()
    if mode != "sandbox":
        return False
    in_testing = False
    try:
        in_testing = bool(current_app.config.get("TESTING"))
    except RuntimeError:
        pass
    return bool(Config.DEBUG or Config.ALLOW_SANDBOX_IN_PRODUCTION or in_testing)


def get_secret_separation_error():
    """Ensure sandbox, live Razorpay, webhook, and auth secrets never reuse the same secret."""
    if is_sandbox_mode():
        sandbox_secret = (Config.SANDBOX_PAYMENT_SECRET or "").strip()
        if not sandbox_secret or is_placeholder_secret(sandbox_secret):
            return None
        auth_secrets = {
            s
            for s in ((Config.SECRET_KEY or "").strip(), (Config.JWT_SECRET_KEY or "").strip())
            if s
        }
        if sandbox_secret in auth_secrets:
            return (
                "SANDBOX_PAYMENT_SECRET must not match authentication SECRET_KEY or JWT_SECRET_KEY."
            )
        live_secrets = {
            s
            for s in ((Config.RAZORPAY_KEY_SECRET or "").strip(), (Config.RAZORPAY_WEBHOOK_SECRET or "").strip())
            if s and not is_placeholder_secret(s)
        }
        if sandbox_secret in live_secrets:
            return (
                "SANDBOX_PAYMENT_SECRET must not match production/test Razorpay secrets."
            )
        return None

    key_secret = (Config.RAZORPAY_KEY_SECRET or "").strip()
    if not key_secret or is_placeholder_secret(key_secret):
        return None
    auth_secrets = {
        s
        for s in ((Config.SECRET_KEY or "").strip(), (Config.JWT_SECRET_KEY or "").strip())
        if s
    }
    if key_secret in auth_secrets:
        return "RAZORPAY_KEY_SECRET must not match authentication SECRET_KEY or JWT_SECRET_KEY."
    sandbox_secret = (Config.SANDBOX_PAYMENT_SECRET or "").strip()
    if sandbox_secret and not is_placeholder_secret(sandbox_secret) and key_secret == sandbox_secret:
        return "RAZORPAY_KEY_SECRET must not match SANDBOX_PAYMENT_SECRET."
    webhook_secret = (Config.RAZORPAY_WEBHOOK_SECRET or "").strip()
    if webhook_secret and not is_placeholder_secret(webhook_secret) and key_secret == webhook_secret:
        return "RAZORPAY_KEY_SECRET and RAZORPAY_WEBHOOK_SECRET must use distinct values."
    return None


def get_signing_secret(explicit_secret=None):
    if explicit_secret is not None:
        return explicit_secret
    if get_secret_separation_error():
        return ""
    if is_sandbox_mode():
        return (Config.SANDBOX_PAYMENT_SECRET or "").strip()
    return (Config.RAZORPAY_KEY_SECRET or "").strip()


def get_gateway_status():
    """Return non-sensitive gateway availability and supported INR methods.

    Never exposes RAZORPAY_KEY_SECRET, RAZORPAY_WEBHOOK_SECRET, or SANDBOX_PAYMENT_SECRET.
    """
    webhook_secret = (Config.RAZORPAY_WEBHOOK_SECRET or "").strip()
    fallback_webhook = (Config.PAYMENT_WEBHOOK_SECRET or "").strip()
    webhook_configured = (not is_placeholder_secret(webhook_secret)) or (not is_placeholder_secret(fallback_webhook))

    if is_sandbox_mode():
        sep_err = get_secret_separation_error()
        sandbox_secret = (Config.SANDBOX_PAYMENT_SECRET or "").strip()
        missing = ["SANDBOX_PAYMENT_SECRET"] if is_placeholder_secret(sandbox_secret) else []
        configured = (len(missing) == 0) and (sep_err is None)
        config_msg = (
            sep_err
            if sep_err
            else (
                None
                if configured
                else (
                    "Sandbox demo payment mode requires SANDBOX_PAYMENT_SECRET to be set in "
                    "backend/.env (without placeholder text)."
                )
            )
        )
        return {
            "provider": "sandbox",
            "sandbox": True,
            "configured": configured,
            "webhook_configured": webhook_configured or configured,
            "key_id": "sbx_demo_inr" if configured else None,
            "missing_credentials": missing,
            "configuration_message": config_msg,
            "supported_methods": [dict(m) for m in SUPPORTED_PAYMENT_METHODS],
        }

    key_id = (Config.RAZORPAY_KEY_ID or "").strip()
    key_secret = (Config.RAZORPAY_KEY_SECRET or "").strip()

    missing = []
    if is_placeholder_secret(key_id):
        missing.append("RAZORPAY_KEY_ID")
    if is_placeholder_secret(key_secret):
        missing.append("RAZORPAY_KEY_SECRET")

    sep_err = get_secret_separation_error()
    configured = (len(missing) == 0) and (sep_err is None)
    config_msg = (
        sep_err
        if sep_err
        else (
            None
            if configured
            else (
                "Payment gateway is not configured yet. Ask the administrator to set valid "
                + " and ".join(missing)
                + " values in backend/.env to process INR payments (or enable PAYMENT_GATEWAY_MODE=sandbox for free offline demos)."
            )
        )
    )

    return {
        "provider": Config.PAYMENT_PROVIDER or "razorpay",
        "sandbox": False,
        "configured": configured,
        "webhook_configured": webhook_configured,
        "key_id": key_id if configured else None,
        "missing_credentials": missing,
        "configuration_message": config_msg,
        "supported_methods": [dict(m) for m in SUPPORTED_PAYMENT_METHODS],
    }


def ensure_payment_schema():
    """Idempotently add gateway columns to donations and create payment tables."""
    global _PAYMENT_SCHEMA_VERIFIED
    try:
        if current_app.config.get("TESTING"):
            return
    except RuntimeError:
        pass
    if _PAYMENT_SCHEMA_VERIFIED:
        return

    conn = None
    try:
        conn = get_db()
        with conn.cursor() as cur:
            donation_cols = {
                "payment_method": "VARCHAR(30) NOT NULL DEFAULT 'legacy' AFTER donor_id",
                "payment_status": "VARCHAR(20) NOT NULL DEFAULT 'paid' AFTER payment_method",
                "provider_order_id": "VARCHAR(100) NULL AFTER payment_status",
                "provider_payment_id": "VARCHAR(100) NULL AFTER provider_order_id",
            }
            for col, ddl in donation_cols.items():
                cur.execute("SHOW COLUMNS FROM donations LIKE %s", (col,))
                if not cur.fetchone():
                    cur.execute(f"ALTER TABLE donations ADD COLUMN {col} {ddl}")
                    if col == "payment_method":
                        cur.execute(
                            "ALTER TABLE donations MODIFY COLUMN payment_method VARCHAR(30) NOT NULL DEFAULT 'upi'"
                        )

            cur.execute(
                """CREATE TABLE IF NOT EXISTS payment_transactions (
                    id                  INT AUTO_INCREMENT PRIMARY KEY,
                    user_id             INT NOT NULL,
                    campaign_id         INT NOT NULL,
                    donation_id         INT NULL,
                    provider            VARCHAR(30) NOT NULL DEFAULT 'razorpay',
                    payment_method      VARCHAR(30) NOT NULL DEFAULT 'upi',
                    amount              DECIMAL(12,2) NOT NULL,
                    amount_paise        BIGINT NOT NULL,
                    currency            VARCHAR(3) NOT NULL DEFAULT 'INR',
                    receipt             VARCHAR(80) NOT NULL UNIQUE,
                    provider_order_id   VARCHAR(100) NULL UNIQUE,
                    provider_payment_id VARCHAR(100) NULL UNIQUE,
                    provider_refund_id  VARCHAR(100) NULL,
                    status              ENUM('pending','paid','failed','cancelled','refunded') NOT NULL DEFAULT 'pending',
                    failure_reason      VARCHAR(255) NULL,
                    created_at          TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at          TIMESTAMP NULL ON UPDATE CURRENT_TIMESTAMP,
                    verified_at         TIMESTAMP NULL,
                    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                    FOREIGN KEY (campaign_id) REFERENCES campaigns(id) ON DELETE CASCADE,
                    FOREIGN KEY (donation_id) REFERENCES donations(id) ON DELETE SET NULL
                ) ENGINE=InnoDB"""
            )

            cur.execute(
                """CREATE TABLE IF NOT EXISTS sandbox_payments (
                    id                  INT AUTO_INCREMENT PRIMARY KEY,
                    provider_order_id   VARCHAR(100) NOT NULL UNIQUE,
                    provider_payment_id VARCHAR(100) NULL UNIQUE,
                    provider_refund_id  VARCHAR(100) NULL,
                    payment_method      VARCHAR(30) NOT NULL DEFAULT 'upi',
                    amount_paise        BIGINT NOT NULL,
                    currency            VARCHAR(3) NOT NULL DEFAULT 'INR',
                    status              ENUM('created','pending','authorized','captured','failed','refunded') NOT NULL DEFAULT 'created',
                    failure_reason      VARCHAR(255) NULL,
                    created_at          TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at          TIMESTAMP NULL ON UPDATE CURRENT_TIMESTAMP
                ) ENGINE=InnoDB"""
            )
        conn.commit()
        _PAYMENT_SCHEMA_VERIFIED = True
    except Exception:
        if conn:
            conn.rollback()
    finally:
        if conn:
            conn.close()


def contains_sensitive_payment_fields(payload):
    """Return sorted list of sensitive card/bank/PIN fields if present anywhere in payload."""
    if not isinstance(payload, dict):
        return []
    found = set()
    for key, val in payload.items():
        lk = str(key or "").strip().lower()
        if lk in FORBIDDEN_PAYMENT_FIELDS and val not in (None, "", []):
            found.add(lk)
        elif isinstance(val, dict):
            found.update(contains_sensitive_payment_fields(val))
    return sorted(found)


def sanitize_failure_reason(raw):
    """Keep short non-sensitive failure description with long digit sequences redacted."""
    text = str(raw or "").strip()
    if not text:
        return None
    redacted = re.sub(r"\d{8,}", "[REDACTED]", text)
    return redacted[:240]


def normalize_payment_method(raw):
    if raw is None or str(raw).strip() == "":
        return "upi"
    return str(raw).strip().lower()


def razorpay_request(method, path, payload=None):
    """Execute authenticated server-side HTTPS call against Razorpay REST API using stdlib."""
    status = get_gateway_status()
    if not status["configured"]:
        raise PaymentGatewayError(
            status["configuration_message"],
            status_code=503,
            code="gateway_not_configured",
        )

    url = f"{RAZORPAY_API_BASE}{path}"
    creds = base64.b64encode(
        f"{Config.RAZORPAY_KEY_ID}:{Config.RAZORPAY_KEY_SECRET}".encode("utf-8")
    ).decode("ascii")
    headers = {
        "Authorization": f"Basic {creds}",
        "Accept": "application/json",
    }
    body_bytes = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        body_bytes = json.dumps(payload).encode("utf-8")

    req = urllib.request.Request(url, data=body_bytes, headers=headers, method=method.upper())
    raw_resp = b""
    status_code = 200
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            status_code = resp.status
            raw_resp = resp.read()
    except urllib.error.HTTPError as exc:
        status_code = exc.code
        raw_resp = exc.read()
    except urllib.error.URLError as exc:
        raise PaymentGatewayError(
            "Unable to reach payment gateway right now. Please try again shortly.",
            status_code=502,
            code="gateway_unreachable",
        ) from exc

    try:
        data = json.loads(raw_resp.decode("utf-8")) if raw_resp else {}
    except (UnicodeDecodeError, ValueError):
        data = {}

    if status_code >= 400:
        err_desc = ((data.get("error") or {}).get("description") or "Payment gateway request failed.")
        raise PaymentGatewayError(
            sanitize_failure_reason(err_desc) or "Payment gateway request failed.",
            status_code=502 if status_code >= 500 else 400,
            code="gateway_rejected",
        )
    return data


def create_provider_order(amount_inr, currency, receipt, notes=None):
    amount_paise = int(round(float(amount_inr) * 100))
    if is_sandbox_mode():
        status = get_gateway_status()
        if not status["configured"]:
            raise PaymentGatewayError(
                status["configuration_message"],
                status_code=503,
                code="gateway_not_configured",
            )
        order_id = f"sbx_order_{secrets.token_hex(8)}"
        method = normalize_payment_method((notes or {}).get("payment_method"))
        query_db(
            """INSERT INTO sandbox_payments (provider_order_id, payment_method, amount_paise, currency, status)
               VALUES (%s,%s,%s,%s,'created')""",
            (order_id, method, amount_paise, currency),
            commit=True,
        )
        return {
            "id": order_id,
            "amount": amount_paise,
            "currency": currency,
            "status": "created",
        }

    return razorpay_request(
        "POST",
        "/orders",
        {
            "amount": amount_paise,
            "currency": currency,
            "receipt": receipt[:40],
            "notes": {str(k): str(v)[:200] for k, v in (notes or {}).items()},
        },
    )


def simulate_sandbox_payment(order_id, payment_method, amount_paise, currency, outcome, reason=None):
    """Simulate a zero-money provider outcome server-side and mint an HMAC checkout signature."""
    if not is_sandbox_mode():
        raise PaymentGatewayError("Sandbox simulator is disabled.", status_code=403, code="sandbox_disabled")

    sep_err = get_secret_separation_error()
    if sep_err:
        raise PaymentGatewayError(sep_err, status_code=503, code="secret_separation_violation")

    secret = get_signing_secret()
    if is_placeholder_secret(secret):
        raise PaymentGatewayError(
            "SANDBOX_PAYMENT_SECRET is not configured.",
            status_code=503,
            code="gateway_not_configured",
        )

    norm_outcome = str(outcome or "captured").strip().lower()
    if norm_outcome not in ("captured", "pending", "failed"):
        raise PaymentGatewayError("Invalid sandbox outcome. Use 'captured', 'pending', or 'failed'.", status_code=400)

    clean_reason = sanitize_failure_reason(reason) if norm_outcome == "failed" else None
    if norm_outcome == "failed" and not clean_reason:
        clean_reason = "Simulated payment declined in demo sandbox"

    existing = query_db(
        "SELECT provider_payment_id FROM sandbox_payments WHERE provider_order_id=%s",
        (order_id,),
        one=True,
    )
    payment_id = (existing or {}).get("provider_payment_id") or f"sbx_pay_{secrets.token_hex(8)}"
    method = normalize_payment_method(payment_method)

    query_db(
        """INSERT INTO sandbox_payments
           (provider_order_id, provider_payment_id, payment_method, amount_paise, currency, status, failure_reason)
           VALUES (%s,%s,%s,%s,%s,%s,%s)
           ON DUPLICATE KEY UPDATE
             provider_payment_id = VALUES(provider_payment_id),
             payment_method = VALUES(payment_method),
             status = VALUES(status),
             failure_reason = VALUES(failure_reason)""",
        (order_id, payment_id, method, int(amount_paise), currency, norm_outcome, clean_reason),
        commit=True,
    )

    if norm_outcome == "failed":
        return {
            "status": "failed",
            "razorpay_order_id": order_id,
            "razorpay_payment_id": payment_id,
            "error_description": clean_reason,
        }

    msg = f"{order_id}|{payment_id}".encode("utf-8")
    sig = hmac.new(secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()
    return {
        "status": norm_outcome,
        "razorpay_order_id": order_id,
        "razorpay_payment_id": payment_id,
        "razorpay_signature": sig,
    }


def _sandbox_row_to_provider_dict(row):
    return {
        "id": row["provider_payment_id"],
        "order_id": row["provider_order_id"],
        "status": row["status"],
        "amount": int(row["amount_paise"]),
        "currency": row["currency"],
        "method": row["payment_method"],
        "error_description": row.get("failure_reason"),
    }


def fetch_provider_payment(payment_id):
    if is_sandbox_mode():
        row = query_db(
            "SELECT * FROM sandbox_payments WHERE provider_payment_id=%s",
            (payment_id,),
            one=True,
        )
        if not row:
            raise PaymentGatewayError("Simulated payment record not found.", status_code=404, code="gateway_rejected")
        return _sandbox_row_to_provider_dict(row)
    return razorpay_request("GET", f"/payments/{payment_id}")


def fetch_order_payments(order_id):
    if is_sandbox_mode():
        rows = query_db(
            "SELECT * FROM sandbox_payments WHERE provider_order_id=%s AND provider_payment_id IS NOT NULL",
            (order_id,),
        ) or []
        return {"items": [_sandbox_row_to_provider_dict(r) for r in rows]}
    return razorpay_request("GET", f"/orders/{order_id}/payments")


def capture_provider_payment(payment_id, amount_paise, currency="INR"):
    if is_sandbox_mode():
        query_db(
            "UPDATE sandbox_payments SET status='captured' WHERE provider_payment_id=%s",
            (payment_id,),
            commit=True,
        )
        return {"id": payment_id, "status": "captured", "amount": int(amount_paise), "currency": currency}
    return razorpay_request(
        "POST",
        f"/payments/{payment_id}/capture",
        {"amount": int(amount_paise), "currency": currency},
    )


def refund_provider_payment(payment_id, amount_paise=None, notes=None):
    if is_sandbox_mode():
        refund_id = f"sbx_rfnd_{secrets.token_hex(6)}"
        query_db(
            "UPDATE sandbox_payments SET status='refunded', provider_refund_id=%s WHERE provider_payment_id=%s",
            (refund_id, payment_id),
            commit=True,
        )
        return {"id": refund_id, "payment_id": payment_id, "status": "processed"}

    body = {}
    if amount_paise is not None:
        body["amount"] = int(amount_paise)
    if notes:
        body["notes"] = {str(k): str(v)[:200] for k, v in notes.items()}
    return razorpay_request("POST", f"/payments/{payment_id}/refund", body)


def verify_checkout_signature(order_id, payment_id, signature, secret=None):
    """Verify Checkout HMAC-SHA256 signature (`order_id|payment_id`)."""
    if secret is None:
        sep_err = get_secret_separation_error()
        if sep_err:
            return False, sep_err, 503
    active_secret = get_signing_secret(secret)
    if is_placeholder_secret(active_secret):
        return False, "Payment gateway verification secret is not configured.", 503
    if not order_id or not payment_id or not signature:
        return False, "Payment order ID, payment ID, and provider signature are required.", 400
    msg = f"{order_id}|{payment_id}".encode("utf-8")
    expected = hmac.new(active_secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, str(signature).strip()):
        return False, "Invalid payment signature. Verification rejected.", 401
    return True, None, 200


def verify_razorpay_webhook_signature(raw_body, signature_header, secret=None):
    """Verify Razorpay X-Razorpay-Signature (HMAC-SHA256 over raw JSON request body)."""
    active_secret = (secret if secret is not None else Config.RAZORPAY_WEBHOOK_SECRET) or ""
    if is_placeholder_secret(active_secret):
        return False, "Razorpay webhook secret is not configured.", 503
    if not signature_header or not isinstance(signature_header, str):
        return False, "Missing Razorpay webhook signature.", 401
    body_bytes = raw_body if isinstance(raw_body, (bytes, bytearray)) else str(raw_body).encode("utf-8")
    expected = hmac.new(active_secret.encode("utf-8"), bytes(body_bytes), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature_header.strip()):
        return False, "Invalid Razorpay webhook signature.", 401
    return True, None, 200
