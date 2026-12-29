# routes/payments.py - End-to-end payment gateway integration (Razorpay INR)
# and verified webhook handling.
#
# Security guarantees:
# - Payment orders and INR paise amounts are created strictly server-side.
# - Browser success claims are NEVER trusted; donations only succeed after
#   HMAC-SHA256 provider signature (+ optional provider API) or webhook verification.
# - Raw card numbers, CVVs, expiry dates, UPI PINs, and bank account details are
#   rejected on arrival and never logged or stored.
# - Supports pending, paid, failed, cancelled, and refunded states idempotently.

import json
import math
import time
from datetime import datetime, timedelta
from flask import Blueprint, request, session, jsonify

from config import Config
from db import get_db, query_db
from ml_model import detector
from blockchain import blockchain
from utils.decorators import login_required
import fraud_risk as fr
import currency as cur_helper
import payment_gateway as pg

payments_bp = Blueprint("payments", __name__, url_prefix="/api/payments")


@payments_bp.route("/config", methods=["GET"])
def payment_config():
    """Expose active payment-provider configuration and supported INR methods (never secrets)."""
    gw = pg.get_gateway_status()
    return jsonify({
        "provider": gw["provider"],
        "sandbox": gw["sandbox"],
        "configured": gw["configured"],
        "webhook_configured": gw["webhook_configured"],
        "key_id": gw["key_id"],
        "missing_credentials": gw["missing_credentials"],
        "configuration_message": gw["configuration_message"],
        "supported_methods": gw["supported_methods"],
        "currency": Config.PAYMENT_CURRENCY,
        "default_currency": Config.DEFAULT_CURRENCY,
        "symbol": "₹",
        "locale": "en-IN",
        "supported_payment_currencies": list(cur_helper.ACTIVE_PAYMENT_CURRENCIES),
        "historical_currencies": ["USD"],
        "usd_to_inr_rate": Config.USD_TO_INR_RATE,
        "webhook_signature_required": True,
    })


def _extract_safe_webhook_fields(payload):
    """Allowlist only non-sensitive IDs, statuses, and currency metadata from verified payloads."""
    if not isinstance(payload, dict):
        return {}

    raw_event = str(payload.get("event") or payload.get("event_type") or payload.get("type") or "").strip().lower()
    nested = payload.get("payload") if isinstance(payload.get("payload"), dict) else {}
    pay_entity = ((nested.get("payment") or {}).get("entity") or {}) if isinstance(nested.get("payment"), dict) else {}
    order_entity = ((nested.get("order") or {}).get("entity") or {}) if isinstance(nested.get("order"), dict) else {}
    refund_entity = ((nested.get("refund") or {}).get("entity") or {}) if isinstance(nested.get("refund"), dict) else {}
    dispute_entity = ((nested.get("dispute") or {}).get("entity") or {}) if isinstance(nested.get("dispute"), dict) else {}

    notes = pay_entity.get("notes") or order_entity.get("notes") or refund_entity.get("notes") or {}
    if not isinstance(notes, dict):
        notes = {}

    raw_cur = (
        pay_entity.get("currency")
        or order_entity.get("currency")
        or refund_entity.get("currency")
        or payload.get("currency")
    )
    provider_order_id = str(
        pay_entity.get("order_id") or order_entity.get("id") or payload.get("razorpay_order_id") or payload.get("order_id") or ""
    ).strip()[:100]
    provider_payment_id = str(
        pay_entity.get("id") or refund_entity.get("payment_id") or dispute_entity.get("payment_id") or payload.get("razorpay_payment_id") or payload.get("payment_id") or ""
    ).strip()[:100]
    provider_refund_id = str(refund_entity.get("id") or payload.get("refund_id") or "").strip()[:100]

    raw_event_id = payload.get("event_id") or payload.get("id")
    if not raw_event_id and raw_event:
        ref_id = provider_refund_id or provider_payment_id or provider_order_id
        if ref_id:
            raw_event_id = f"rzp_{raw_event}_{ref_id}"

    return {
        "event_id": str(raw_event_id or "").strip()[:120],
        "event_type": raw_event,
        "user_id": payload.get("user_id") or notes.get("user_id"),
        "donation_id": payload.get("donation_id") or notes.get("donation_id"),
        "campaign_id": payload.get("campaign_id") or notes.get("campaign_id"),
        "provider_order_id": provider_order_id or None,
        "provider_payment_id": provider_payment_id or None,
        "provider_refund_id": provider_refund_id or None,
        "payment_method": (pay_entity.get("method") or notes.get("payment_method") or payload.get("payment_method")),
        "amount_paise": pay_entity.get("amount") or order_entity.get("amount") or refund_entity.get("amount"),
        "currency": str(raw_cur).strip().upper() if raw_cur is not None and str(raw_cur).strip() else None,
        "failure_reason": pg.sanitize_failure_reason(
            pay_entity.get("error_description") or pay_entity.get("error_reason") or payload.get("error_description")
        ),
        "outcome": str(payload.get("outcome") or "").strip().lower(),
    }


def _to_int(val):
    if val is None or val == "":
        return None
    try:
        return int(val)
    except (TypeError, ValueError):
        return None


def _reject_if_sensitive(data):
    bad = pg.contains_sensitive_payment_fields(data)
    if bad:
        return jsonify({
            "error": (
                "Raw card numbers, CVVs, PINs, and bank account details must never be sent to or "
                "stored by the server. Complete payment details inside Razorpay Checkout."
            ),
            "code": "sensitive_payment_data_rejected",
        }), 400
    return None


def _record_failure_signal(cur_or_none, user_id, entity_id, reason_msg=None, provider_event_id=None):
    """Record a non-PII payment failure audit entry and flag repeat failures for review."""
    if not user_id:
        return 0, False
    fr.record_risk_event(
        entity_type="payment",
        entity_id=entity_id or user_id,
        user_id=user_id,
        event_type="payment_failure",
        risk_level="Low",
        reason_codes=["PAYMENT_ATTEMPT_FAILED"],
        review_status="info",
        provider_event_id=provider_event_id,
        cur=cur_or_none,
    )
    one_hour_ago = datetime.now() - timedelta(hours=1)
    if cur_or_none is not None:
        cur_or_none.execute(
            """SELECT COUNT(*) AS cnt FROM fraud_risk_events
               WHERE user_id=%s AND event_type='payment_failure' AND created_at >= %s""",
            (user_id, one_hour_ago),
        )
        row = cur_or_none.fetchone()
    else:
        row = query_db(
            """SELECT COUNT(*) AS cnt FROM fraud_risk_events
               WHERE user_id=%s AND event_type='payment_failure' AND created_at >= %s""",
            (user_id, one_hour_ago),
            one=True,
        )
    failure_count = int((row or {}).get("cnt") or 0)
    flagged = failure_count >= Config.FRAUD_PAYMENT_FAILURES_THRESHOLD
    if flagged:
        fr.record_risk_event(
            entity_type="account",
            entity_id=user_id,
            user_id=user_id,
            event_type="repeated_payment_failures",
            risk_level="Medium",
            reason_codes=["REPEATED_PAYMENT_FAILURES"],
            review_status="pending_review",
            cur=cur_or_none,
        )
        fr.notify_admins(
            "Risk Alert: Repeated payment failures",
            f"Account #{user_id} recorded {failure_count} verified payment failures within 1 hour "
            f"(reason: REPEATED_PAYMENT_FAILURES). Flagged for review without locking account.",
            ntype="warning",
            cur=cur_or_none,
        )
        msg = (
            "We noticed repeated failed payment attempts on your account. "
            "Please verify your payment method with your provider or contact support."
        )
        if cur_or_none is not None:
            cur_or_none.execute(
                """INSERT INTO notifications (user_id, title, message, type)
                   VALUES (%s,%s,%s,'info')""",
                (user_id, "Payment check notice", msg),
            )
        else:
            query_db(
                """INSERT INTO notifications (user_id, title, message, type)
                   VALUES (%s,%s,%s,'info')""",
                (user_id, "Payment check notice", msg),
                commit=True,
            )
    return failure_count, flagged


@payments_bp.route("/create-order", methods=["POST"])
@login_required
def create_payment_order():
    """Create a pending Razorpay INR order server-side after validating campaign/amount/method."""
    fr.ensure_fraud_schema()
    cur_helper.ensure_currency_schema()
    pg.ensure_payment_schema()

    data = request.get_json(force=True) or {}
    bad_resp = _reject_if_sensitive(data)
    if bad_resp:
        return bad_resp

    campaign_id = _to_int(data.get("campaign_id"))
    if not campaign_id:
        return jsonify({"error": "Valid campaign_id is required."}), 400

    try:
        raw_amount = float(data.get("amount"))
        if not math.isfinite(raw_amount):
            raise ValueError
        amount = round(raw_amount, 2)
        if amount < 1 or amount > 10_000_000:
            raise ValueError
    except (TypeError, ValueError):
        return jsonify({"error": "Donation amount must be between ₹1 and ₹1,00,00,000."}), 400

    donation_currency = cur_helper.normalize_currency(Config.PAYMENT_CURRENCY, "INR")
    req_currency = data.get("currency")
    if req_currency is not None and cur_helper.normalize_currency(req_currency) != donation_currency:
        return jsonify({"error": f"Payments only accept {donation_currency} (Indian Rupees)."}), 400

    payment_method = pg.normalize_payment_method(data.get("payment_method"))
    if payment_method not in pg.SUPPORTED_METHOD_IDS:
        return jsonify({
            "error": f"Unsupported payment method '{payment_method}'. Choose from: {', '.join(sorted(pg.SUPPORTED_METHOD_IDS))}."
        }), 400

    gw = pg.get_gateway_status()
    if not gw["configured"]:
        return jsonify({
            "error": gw["configuration_message"],
            "code": "gateway_not_configured",
            "missing_credentials": gw["missing_credentials"],
        }), 503

    user_id = session["user_id"]
    donor = query_db(
        "SELECT username, email, full_name, profile_complete, is_admin FROM users WHERE id=%s",
        (user_id,),
        one=True,
    )
    if not donor:
        return jsonify({"error": "Authentication required."}), 401
    if not donor.get("profile_complete") and not donor.get("is_admin"):
        return jsonify({
            "error": "Please complete your profile details in the Dashboard before making a donation.",
            "code": "profile_incomplete",
        }), 403

    campaign = query_db("SELECT * FROM campaigns WHERE id=%s", (campaign_id,), one=True)
    if not campaign:
        return jsonify({"error": "Campaign not found."}), 404
    if campaign["status"] != "approved" or not campaign["is_active"]:
        return jsonify({"error": "This campaign is not currently accepting donations."}), 400
    if float(campaign["current_amount"]) >= float(campaign["goal_amount"]):
        return jsonify({"error": "This campaign has already reached its funding goal."}), 400

    receipt = f"cfp_{campaign_id}_{user_id}_{int(time.time() * 1000)}"[:40]
    try:
        provider_order = pg.create_provider_order(
            amount_inr=amount,
            currency=donation_currency,
            receipt=receipt,
            notes={
                "campaign_id": str(campaign_id),
                "user_id": str(user_id),
                "payment_method": payment_method,
            },
        )
    except pg.PaymentGatewayError as exc:
        return jsonify({"error": exc.message, "code": exc.code}), exc.status_code

    provider_order_id = str(provider_order.get("id") or "").strip()
    expected_paise = int(round(amount * 100))
    provider_paise = _to_int(provider_order.get("amount")) or expected_paise
    provider_currency = cur_helper.normalize_currency(provider_order.get("currency"), donation_currency)
    if not provider_order_id or provider_paise != expected_paise or provider_currency != donation_currency:
        return jsonify({"error": "Payment gateway returned inconsistent order details."}), 502

    payment_tx_id = query_db(
        """INSERT INTO payment_transactions
           (user_id, campaign_id, provider, payment_method, amount, amount_paise, currency, receipt, provider_order_id, status)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,'pending')""",
        (
            user_id,
            campaign_id,
            gw["provider"],
            payment_method,
            amount,
            expected_paise,
            donation_currency,
            receipt,
            provider_order_id,
        ),
        commit=True,
    )

    return jsonify({
        "payment_id": payment_tx_id,
        "order_id": provider_order_id,
        "amount": amount,
        "amount_paise": expected_paise,
        "currency": donation_currency,
        "payment_method": payment_method,
        "status": "pending",
        "provider": gw["provider"],
        "sandbox": gw["sandbox"],
        "key_id": gw["key_id"],
        "campaign_id": campaign_id,
        "campaign_title": campaign["title"],
        "receipt": receipt,
        "prefill": {
            "name": donor.get("full_name") or donor.get("username") or "",
            "email": donor.get("email") or "",
        },
    }), 201


def finalize_verified_payment(
    order_id,
    provider_payment_id,
    payment_method=None,
    verified_amount_paise=None,
    verified_currency=None,
    expected_user_id=None,
    expected_campaign_id=None,
):
    """Atomically and idempotently finalize a gateway-verified INR payment as a paid donation."""
    now = datetime.now()
    donation_id = None
    campaign_title = ""
    amount = 0.0
    anomaly_score = 0.0
    is_suspicious = False

    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT * FROM payment_transactions WHERE provider_order_id=%s FOR UPDATE",
                (order_id,),
            )
            ptx = cur.fetchone()
            if not ptx:
                conn.rollback()
                return 404, {"error": "Payment order not found."}

            if expected_user_id is not None and int(ptx["user_id"]) != int(expected_user_id):
                conn.rollback()
                return 403, {"error": "You are not authorized to verify this payment order."}

            if expected_campaign_id is not None and int(ptx["campaign_id"]) != int(expected_campaign_id):
                conn.rollback()
                return 400, {"error": "Payment order does not belong to this campaign."}

            if ptx["status"] == "refunded":
                conn.rollback()
                return 409, {"error": "This payment has already been refunded."}
            if ptx["status"] == "cancelled":
                conn.rollback()
                return 409, {"error": "This payment order was cancelled and cannot be settled."}

            # Idempotent return if checkout callback AND webhook both arrive
            if ptx["status"] == "paid" and ptx.get("donation_id"):
                cur.execute("SELECT * FROM donations WHERE id=%s", (ptx["donation_id"],))
                existing_don = cur.fetchone() or {}
                cur.execute("SELECT * FROM campaigns WHERE id=%s", (ptx["campaign_id"],))
                camp_row = cur.fetchone() or {}
                conn.commit()
                tx_hash = existing_don.get("tx_hash") or ""
                camp_cur = cur_helper.normalize_currency(camp_row.get("currency"), Config.DEFAULT_CURRENCY)
                don_cur = cur_helper.normalize_currency(ptx["currency"], Config.DEFAULT_CURRENCY)
                amt = float(ptx["amount"])
                reasons = fr.parse_reason_codes(existing_don.get("risk_reasons"))
                is_sus = bool(existing_don.get("is_suspicious"))
                return 200, {
                    "already_verified": True,
                    "message": (
                        "Your donation has been received and queued for standard verification review."
                        if is_sus
                        else "Donation accepted."
                    ),
                    "payment_id": ptx["id"],
                    "order_id": order_id,
                    "provider_payment_id": ptx.get("provider_payment_id") or provider_payment_id,
                    "payment_method": ptx.get("payment_method") or payment_method or "upi",
                    "payment_status": "paid",
                    "donation_id": ptx["donation_id"],
                    "amount": amt,
                    "currency": don_cur,
                    "amount_inr": cur_helper.to_inr(amt, don_cur),
                    "is_suspicious": is_sus,
                    "anomaly_score": existing_don.get("anomaly_score") or 0.0,
                    "risk_level": existing_don.get("risk_level") or "Low",
                    "reason_codes": reasons,
                    "review_status": existing_don.get("review_status") or "none",
                    "blockchain": {
                        "success": bool(tx_hash),
                        "tx_hash": tx_hash,
                        "error": None if tx_hash else "Recorded previously",
                        "etherscan_url": f"{Config.ETHERSCAN_BASE_URL}{tx_hash}" if tx_hash else None,
                    },
                    "campaign_currency": camp_cur,
                    "campaign_current_amount": float(camp_row.get("current_amount") or 0),
                    "campaign_current_amount_inr": cur_helper.to_inr(camp_row.get("current_amount") or 0, camp_cur),
                    "goal_reached": float(camp_row.get("current_amount") or 0) >= float(camp_row.get("goal_amount") or 0),
                }

            donation_currency = cur_helper.normalize_currency(ptx["currency"], Config.PAYMENT_CURRENCY)
            if verified_currency is not None and cur_helper.normalize_currency(verified_currency) != donation_currency:
                conn.rollback()
                return 400, {"error": f"Payment currency mismatch; expected {donation_currency}."}

            if verified_amount_paise is not None and int(verified_amount_paise) != int(ptx["amount_paise"]):
                conn.rollback()
                return 400, {"error": "Payment amount mismatch against server order."}

            user_id = int(ptx["user_id"])
            campaign_id = int(ptx["campaign_id"])
            amount = float(ptx["amount"])
            method = pg.normalize_payment_method(payment_method or ptx.get("payment_method"))
            if method not in pg.SUPPORTED_METHOD_IDS:
                method = pg.normalize_payment_method(ptx.get("payment_method"))

            cur.execute("SELECT username, profile_complete, is_admin FROM users WHERE id=%s", (user_id,))
            donor = cur.fetchone()
            if not donor:
                conn.rollback()
                return 404, {"error": "Donor account not found."}

            cur.execute("SELECT * FROM campaigns WHERE id=%s FOR UPDATE", (campaign_id,))
            campaign = cur.fetchone()
            if not campaign:
                conn.rollback()
                return 404, {"error": "Campaign not found."}
            if campaign["status"] != "approved" or not campaign["is_active"]:
                conn.rollback()
                return 400, {"error": "This campaign is not currently accepting donations."}
            if float(campaign["current_amount"]) >= float(campaign["goal_amount"]):
                conn.rollback()
                return 400, {"error": "This campaign has already reached its funding goal."}

            campaign_title = campaign["title"]
            campaign_currency = cur_helper.normalize_currency(campaign.get("currency"), Config.DEFAULT_CURRENCY)
            credit_amount = cur_helper.convert_amount(amount, donation_currency, campaign_currency)

            signals = fr.collect_donation_signals(cur, user_id, campaign_id, now)
            ml_amount_usd = cur_helper.to_usd(amount, donation_currency)
            ml_suspicious, anomaly_score = detector.predict(ml_amount_usd, signals["frequency_1h"], now.hour)
            risk = fr.assess_donation_risk(
                amount=amount,
                currency=donation_currency,
                frequency_1h=signals["frequency_1h"],
                ml_is_suspicious=ml_suspicious,
                ml_score=anomaly_score,
                payment_failures_1h=signals["payment_failures_1h"],
                account_changes_30m=signals["account_changes_30m"],
                campaign_changes_1h=signals["campaign_changes_1h"],
                verified_dispute_count=signals["verified_dispute_count"],
                campaign_avg_amount=signals["campaign_avg_amount"],
                campaign_avg_currency="INR",
                campaign_donation_count=signals["campaign_donation_count"],
                now=now,
            )
            is_suspicious = risk["is_suspicious"]
            risk_level = risk["risk_level"]
            reason_codes = risk["reason_codes"]
            reasons_json = fr.serialize_reason_codes(reason_codes)

            cur.execute(
                """INSERT INTO donations
                   (amount, currency, campaign_id, donor_id, payment_method, payment_status,
                    provider_order_id, provider_payment_id, is_suspicious, anomaly_score,
                    risk_level, risk_reasons, review_status, tx_hash)
                   VALUES (%s,%s,%s,%s,%s,'paid',%s,%s,%s,%s,%s,%s,%s,'')""",
                (
                    amount, donation_currency, campaign_id, user_id, method,
                    order_id, provider_payment_id, int(is_suspicious),
                    anomaly_score, risk_level, reasons_json, risk["review_status"],
                ),
            )
            donation_id = cur.lastrowid

            cur.execute(
                """UPDATE payment_transactions
                   SET status='paid', donation_id=%s, provider_payment_id=%s, payment_method=%s,
                       failure_reason=NULL, verified_at=NOW()
                   WHERE id=%s""",
                (donation_id, provider_payment_id, method, ptx["id"]),
            )

            if is_suspicious:
                fr.record_risk_event(
                    cur=cur,
                    entity_type="donation",
                    entity_id=donation_id,
                    user_id=user_id,
                    event_type="donation_risk",
                    risk_score=anomaly_score,
                    risk_level=risk_level,
                    reason_codes=reason_codes,
                    review_status="pending_review",
                )

            cur.execute(
                "UPDATE campaigns SET current_amount = current_amount + %s WHERE id=%s",
                (credit_amount, campaign_id),
            )
            cur.execute("SELECT * FROM campaigns WHERE id=%s", (campaign_id,))
            updated_campaign = cur.fetchone()
            goal_reached = float(updated_campaign["current_amount"]) >= float(updated_campaign["goal_amount"])
            formatted_amount = cur_helper.format_inr(amount)
            goal_inr_formatted = cur_helper.format_inr(
                cur_helper.to_inr(updated_campaign["goal_amount"], campaign_currency)
            )

            cur.execute(
                """INSERT INTO notifications (user_id, title, message, type)
                   VALUES (%s,%s,%s,%s)""",
                (
                    user_id,
                    "Donation confirmed" if not is_suspicious else "Donation received — under review",
                    f"Your {formatted_amount} ({method.upper()}) donation to \"{campaign_title}\" was verified"
                    + (" and queued for routine verification review. No action is needed from you." if is_suspicious else "."),
                    "info" if is_suspicious else "success",
                ),
            )

            if campaign["creator_id"] != user_id:
                cur.execute(
                    """INSERT INTO notifications (user_id, title, message, type)
                       VALUES (%s,%s,%s,%s)""",
                    (
                        campaign["creator_id"],
                        "New donation received" if not is_suspicious else "Donation queued for routine review",
                        f"Your campaign \"{campaign_title}\" received a verified {formatted_amount} ({method.upper()}) donation"
                        + (" (queued for standard admin review)." if is_suspicious else "."),
                        "warning" if is_suspicious else "info",
                    ),
                )
            if goal_reached:
                cur.execute(
                    """INSERT INTO notifications (user_id, title, message, type)
                       VALUES (%s,%s,%s,'success')""",
                    (
                        campaign["creator_id"],
                        "Funding goal reached!",
                        f"Congratulations! Your campaign \"{campaign_title}\" has reached its "
                        f"{goal_inr_formatted} goal and automatically closed to new donations.",
                    ),
                )

            if is_suspicious:
                reasons_summary = ", ".join(reason_codes)
                fr.notify_admins(
                    f"Fraud Alert ({risk_level} Risk): Donation review needed",
                    f"Donation #{donation_id} ({formatted_amount} via {method.upper()}) by "
                    f"{donor.get('username') or f'User #{user_id}'} to \"{campaign_title}\" "
                    f"was flagged for review at {risk['flagged_at']} "
                    f"(reasons: {reasons_summary}; score: {anomaly_score:.3f}).",
                    ntype="warning",
                    exclude_user_id=user_id if user_id == campaign["creator_id"] else None,
                    cur=cur,
                )
            conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    try:
        result = blockchain.store_donation(
            donation_id=donation_id, campaign_title=campaign_title,
            amount=amount, anomaly_score=anomaly_score, is_suspicious=is_suspicious,
        )
    except Exception:
        result = {"success": False, "tx_hash": None, "error": "Blockchain RPC unavailable"}

    tx_hash = ""
    if isinstance(result, dict) and result.get("success") and result.get("tx_hash"):
        tx_hash = result["tx_hash"]
        query_db("UPDATE donations SET tx_hash=%s WHERE id=%s", (tx_hash, donation_id), commit=True)

    return 201, {
        "message": (
            "Your donation has been received and queued for standard verification review."
            if is_suspicious
            else "Donation verified and accepted."
        ),
        "payment_id": ptx["id"],
        "order_id": order_id,
        "provider_payment_id": provider_payment_id,
        "payment_method": method,
        "payment_status": "paid",
        "donation_id": donation_id,
        "amount": amount,
        "currency": donation_currency,
        "amount_inr": cur_helper.to_inr(amount, donation_currency),
        "is_suspicious": is_suspicious,
        "anomaly_score": anomaly_score,
        "risk_level": risk_level,
        "reason_codes": reason_codes,
        "review_status": risk["review_status"],
        "flagged_at": risk["flagged_at"],
        "false_positive_mitigated": risk["false_positive_mitigated"],
        "blockchain": {
            "success": result.get("success", False),
            "tx_hash": tx_hash,
            "error": result.get("error"),
            "etherscan_url": f"{Config.ETHERSCAN_BASE_URL}{tx_hash}" if tx_hash else None,
        },
        "campaign_currency": campaign_currency,
        "campaign_current_amount": float(updated_campaign["current_amount"]),
        "campaign_current_amount_inr": cur_helper.to_inr(updated_campaign["current_amount"], campaign_currency),
        "goal_reached": goal_reached,
    }


def _mark_order_failed(order_id, user_id=None, provider_payment_id=None, reason=None, provider_event_id=None):
    """Transition a pending order to 'failed' (never downgrading a paid/refunded order)."""
    clean_reason = pg.sanitize_failure_reason(reason) or "Payment failed with provider."
    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM payment_transactions WHERE provider_order_id=%s FOR UPDATE", (order_id,))
            ptx = cur.fetchone()
            if not ptx:
                conn.rollback()
                return 404, {"error": "Payment order not found."}
            if user_id is not None and int(ptx["user_id"]) != int(user_id):
                conn.rollback()
                return 403, {"error": "You are not authorized to update this payment order."}
            if ptx["status"] in ("paid", "refunded"):
                conn.rollback()
                return 409, {"error": f"Cannot mark a {ptx['status']} payment as failed."}

            cur.execute(
                """UPDATE payment_transactions
                   SET status='failed', provider_payment_id=COALESCE(%s, provider_payment_id), failure_reason=%s
                   WHERE id=%s""",
                (provider_payment_id, clean_reason, ptx["id"]),
            )
            failure_count, flagged = _record_failure_signal(
                cur, ptx["user_id"], ptx["id"], clean_reason, provider_event_id=provider_event_id
            )
            conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    return 200, {
        "order_id": order_id,
        "status": "failed",
        "failure_reason": clean_reason,
        "failure_count_1h": failure_count,
        "flagged_for_review": flagged,
    }


def verify_and_finalize_order(
    *,
    order_id,
    payment_id,
    signature,
    expected_user_id=None,
    expected_campaign_id=None,
    payment_method=None,
):
    """Verify HMAC-SHA256 provider signature + Razorpay payment state before crediting donation."""
    if not pg.is_sandbox_mode() and (
        str(order_id or "").startswith("sbx_") or str(payment_id or "").startswith("sbx_")
    ):
        return 400, {
            "error": "Sandbox payment identifiers cannot be verified outside sandbox mode.",
            "code": "sandbox_id_rejected_in_live_mode",
            "verified": False,
        }
    ok, err_msg, code = pg.verify_checkout_signature(order_id, payment_id, signature)
    if not ok:
        return code, {"error": err_msg, "verified": False}

    verified_method = payment_method
    verified_amount_paise = None
    verified_currency = None

    if pg.is_sandbox_mode() or Config.RAZORPAY_VERIFY_PROVIDER_API:
        try:
            provider_payment = pg.fetch_provider_payment(payment_id)
        except pg.PaymentGatewayError as exc:
            return exc.status_code, {"error": exc.message, "code": exc.code}

        p_order_id = str(provider_payment.get("order_id") or "").strip()
        if p_order_id and p_order_id != order_id:
            return 400, {"error": "Provider payment does not match order ID.", "verified": False}

        p_status = str(provider_payment.get("status") or "").strip().lower()
        p_currency = cur_helper.normalize_currency(provider_payment.get("currency"), Config.PAYMENT_CURRENCY)
        p_amount = _to_int(provider_payment.get("amount"))

        if p_currency != Config.PAYMENT_CURRENCY:
            return 400, {"error": f"Unsupported payment currency '{p_currency}'. Expected {Config.PAYMENT_CURRENCY}."}

        if p_status == "failed":
            _, fail_body = _mark_order_failed(
                order_id,
                user_id=expected_user_id,
                provider_payment_id=payment_id,
                reason=provider_payment.get("error_description") or provider_payment.get("error_reason"),
            )
            return 402, {"error": fail_body.get("failure_reason") or "Payment failed with provider.", "status": "failed", "verified": False}

        if p_status in ("created", "pending"):
            return 202, {
                "verified": False,
                "status": "pending",
                "order_id": order_id,
                "message": "Payment is still pending confirmation from your bank or UPI app. It will be credited automatically once settled.",
            }

        if p_status == "authorized":
            if p_amount is None:
                return 400, {"error": "Authorized payment amount missing."}
            try:
                captured = pg.capture_provider_payment(payment_id, p_amount, p_currency)
                p_status = str(captured.get("status") or "captured").strip().lower()
            except pg.PaymentGatewayError as exc:
                return exc.status_code, {"error": exc.message, "code": exc.code}

        if p_status != "captured":
            return 400, {"error": f"Payment status '{p_status}' cannot be completed.", "status": p_status}

        verified_method = provider_payment.get("method") or verified_method
        verified_amount_paise = p_amount
        verified_currency = p_currency

    return finalize_verified_payment(
        order_id=order_id,
        provider_payment_id=payment_id,
        payment_method=verified_method,
        verified_amount_paise=verified_amount_paise,
        verified_currency=verified_currency,
        expected_user_id=expected_user_id,
        expected_campaign_id=expected_campaign_id,
    )


@payments_bp.route("/verify", methods=["POST"])
@login_required
def verify_payment():
    """Verify Razorpay signature (+ provider payment status) before marking a donation paid."""
    fr.ensure_fraud_schema()
    cur_helper.ensure_currency_schema()
    pg.ensure_payment_schema()

    data = request.get_json(force=True) or {}
    bad_resp = _reject_if_sensitive(data)
    if bad_resp:
        return bad_resp

    # Intentionally ignore any client-supplied status/paid/amount/currency fields.
    order_id = str(data.get("razorpay_order_id") or data.get("order_id") or "").strip()
    payment_id = str(data.get("razorpay_payment_id") or data.get("payment_id") or "").strip()
    signature = str(data.get("razorpay_signature") or data.get("signature") or "").strip()
    method = data.get("payment_method")

    status_code, body = verify_and_finalize_order(
        order_id=order_id,
        payment_id=payment_id,
        signature=signature,
        expected_user_id=session["user_id"],
        payment_method=method,
    )
    return jsonify(body), status_code


@payments_bp.route("/sandbox/simulate", methods=["POST"])
@login_required
def sandbox_simulate_outcome():
    """Simulate a zero-money provider outcome (captured/pending/failed) in local sandbox mode."""
    pg.ensure_payment_schema()
    data = request.get_json(force=True) or {}
    bad_resp = _reject_if_sensitive(data)
    if bad_resp:
        return bad_resp

    if not pg.is_sandbox_mode():
        return jsonify({"error": "Sandbox payment simulator is disabled."}), 403

    order_id = str(data.get("order_id") or data.get("razorpay_order_id") or "").strip()
    if not order_id:
        return jsonify({"error": "order_id is required."}), 400

    ptx = query_db("SELECT * FROM payment_transactions WHERE provider_order_id=%s", (order_id,), one=True)
    if not ptx:
        return jsonify({"error": "Payment order not found."}), 404
    if int(ptx["user_id"]) != int(session["user_id"]) and not session.get("is_admin"):
        return jsonify({"error": "You are not authorized to simulate this payment order."}), 403
    if ptx["status"] in ("paid", "refunded", "cancelled"):
        return jsonify({"error": f"Cannot simulate outcome for a {ptx['status']} payment order."}), 409

    outcome = str(data.get("outcome") or "captured").strip().lower()
    method = pg.normalize_payment_method(data.get("payment_method") or ptx.get("payment_method"))
    reason = data.get("reason") or data.get("description")

    try:
        result = pg.simulate_sandbox_payment(
            order_id=order_id,
            payment_method=method,
            amount_paise=int(ptx["amount_paise"]),
            currency=ptx["currency"],
            outcome=outcome,
            reason=reason,
        )
    except pg.PaymentGatewayError as exc:
        return jsonify({"error": exc.message, "code": exc.code}), exc.status_code

    return jsonify(result), 200


@payments_bp.route("/cancel", methods=["POST"])
@login_required
def cancel_payment():
    """Record user checkout cancellation without crediting the campaign."""
    pg.ensure_payment_schema()
    data = request.get_json(force=True) or {}
    order_id = str(data.get("order_id") or data.get("razorpay_order_id") or "").strip()
    if not order_id:
        return jsonify({"error": "order_id is required."}), 400

    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM payment_transactions WHERE provider_order_id=%s FOR UPDATE", (order_id,))
            ptx = cur.fetchone()
            if not ptx:
                conn.rollback()
                return jsonify({"error": "Payment order not found."}), 404
            if int(ptx["user_id"]) != int(session["user_id"]):
                conn.rollback()
                return jsonify({"error": "You are not authorized to cancel this payment order."}), 403
            if ptx["status"] in ("paid", "refunded"):
                conn.rollback()
                return jsonify({"error": f"Cannot cancel a {ptx['status']} payment."}), 409
            if ptx["status"] == "cancelled":
                conn.commit()
                return jsonify({
                    "order_id": order_id,
                    "status": "cancelled",
                    "message": "Payment was already cancelled. No amount was charged.",
                }), 200
            cur.execute(
                """UPDATE payment_transactions
                   SET status='cancelled', failure_reason='Checkout cancelled by user'
                   WHERE id=%s""",
                (ptx["id"],),
            )
            conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    return jsonify({
        "order_id": order_id,
        "status": "cancelled",
        "message": "Payment cancelled before completion. No amount was charged.",
    }), 200


@payments_bp.route("/failure", methods=["POST"])
@login_required
def report_payment_failure():
    """Record checkout failure safely (sanitized error details only) without crediting donation."""
    fr.ensure_fraud_schema()
    pg.ensure_payment_schema()
    data = request.get_json(force=True) or {}
    bad_resp = _reject_if_sensitive(data)
    if bad_resp:
        return bad_resp

    order_id = str(data.get("order_id") or data.get("razorpay_order_id") or "").strip()
    if not order_id:
        return jsonify({"error": "order_id is required."}), 400

    payment_id = str(data.get("razorpay_payment_id") or data.get("payment_id") or "").strip() or None
    reason = data.get("description") or data.get("reason") or data.get("error_description") or data.get("reason_code")
    status_code, body = _mark_order_failed(
        order_id=order_id,
        user_id=session["user_id"],
        provider_payment_id=payment_id,
        reason=reason,
    )
    return jsonify(body), status_code


@payments_bp.route("/mine", methods=["GET"])
@login_required
def my_payments():
    """List current user's payment attempts across all lifecycle states (pending, paid, failed, cancelled, refunded)."""
    cur_helper.ensure_currency_schema()
    pg.ensure_payment_schema()
    rows = query_db(
        """SELECT pt.*, c.title AS campaign_title
           FROM payment_transactions pt
           JOIN campaigns c ON pt.campaign_id = c.id
           WHERE pt.user_id=%s
           ORDER BY pt.created_at DESC, pt.id DESC""",
        (session["user_id"],),
    ) or []
    for r in rows:
        cur = cur_helper.normalize_currency(r.get("currency"), Config.PAYMENT_CURRENCY)
        amt = float(r.get("amount") or 0)
        r["currency"] = cur
        r["amount"] = amt
        r["amount_inr"] = cur_helper.to_inr(amt, cur)
    return jsonify(rows)


@payments_bp.route("/<int:payment_id>/sync", methods=["POST"])
@login_required
def sync_pending_payment(payment_id):
    """Query provider API for a pending payment order to reconcile bank/UPI confirmation."""
    fr.ensure_fraud_schema()
    cur_helper.ensure_currency_schema()
    pg.ensure_payment_schema()

    ptx = query_db("SELECT * FROM payment_transactions WHERE id=%s", (payment_id,), one=True)
    if not ptx:
        return jsonify({"error": "Payment record not found."}), 404
    if int(ptx["user_id"]) != int(session["user_id"]) and not session.get("is_admin"):
        return jsonify({"error": "Not authorized."}), 403
    if ptx["status"] != "pending":
        return jsonify({"payment_id": payment_id, "order_id": ptx["provider_order_id"], "status": ptx["status"]}), 200

    try:
        items_resp = pg.fetch_order_payments(ptx["provider_order_id"])
    except pg.PaymentGatewayError as exc:
        return jsonify({"error": exc.message, "code": exc.code}), exc.status_code

    items = items_resp.get("items") or []
    captured = next((p for p in items if str(p.get("status") or "").lower() in ("captured", "authorized")), None)
    if captured:
        pid = str(captured.get("id") or "").strip()
        p_status = str(captured.get("status") or "").lower()
        p_amt = _to_int(captured.get("amount")) or int(ptx["amount_paise"])
        p_cur = cur_helper.normalize_currency(captured.get("currency"), Config.PAYMENT_CURRENCY)
        if p_status == "authorized":
            pg.capture_provider_payment(pid, p_amt, p_cur)
        code, body = finalize_verified_payment(
            order_id=ptx["provider_order_id"],
            provider_payment_id=pid,
            payment_method=captured.get("method"),
            verified_amount_paise=p_amt,
            verified_currency=p_cur,
        )
        return jsonify(body), code

    failed = next((p for p in items if str(p.get("status") or "").lower() == "failed"), None)
    if failed:
        code, body = _mark_order_failed(
            order_id=ptx["provider_order_id"],
            provider_payment_id=failed.get("id"),
            reason=failed.get("error_description") or failed.get("error_reason"),
        )
        return jsonify(body), code

    return jsonify({
        "payment_id": payment_id,
        "order_id": ptx["provider_order_id"],
        "status": "pending",
        "message": "Payment is still awaiting confirmation from the provider.",
    }), 202


def process_payment_refund(*, provider_payment_id=None, payment_tx_id=None, refund_id=None, refund_reason=None):
    """Idempotently mark a paid payment + donation refunded and deduct campaign credit."""
    clean_reason = pg.sanitize_failure_reason(refund_reason) or "Refunded via payment provider"
    conn = get_db()
    try:
        with conn.cursor() as cur:
            if payment_tx_id is not None:
                cur.execute("SELECT * FROM payment_transactions WHERE id=%s FOR UPDATE", (payment_tx_id,))
            else:
                cur.execute("SELECT * FROM payment_transactions WHERE provider_payment_id=%s FOR UPDATE", (provider_payment_id,))
            ptx = cur.fetchone()
            if not ptx:
                conn.rollback()
                return 404, {"error": "Referenced payment transaction not found."}

            if ptx["status"] == "refunded":
                conn.commit()
                return 200, {
                    "refunded": True,
                    "duplicate": True,
                    "payment_id": ptx["id"],
                    "donation_id": ptx.get("donation_id"),
                    "refund_id": ptx.get("provider_refund_id") or refund_id,
                    "status": "refunded",
                }
            if ptx["status"] != "paid":
                conn.rollback()
                return 409, {"error": f"Only paid transactions can be refunded (current status: {ptx['status']})."}

            donation_id = ptx.get("donation_id")
            campaign_id = ptx["campaign_id"]
            cur.execute("SELECT * FROM campaigns WHERE id=%s FOR UPDATE", (campaign_id,))
            campaign = cur.fetchone()

            credit_to_deduct = 0.0
            don_currency = cur_helper.normalize_currency(ptx["currency"], Config.DEFAULT_CURRENCY)
            don_amount = float(ptx["amount"])
            if donation_id:
                cur.execute("SELECT * FROM donations WHERE id=%s FOR UPDATE", (donation_id,))
                don = cur.fetchone()
                if don:
                    don_currency = cur_helper.normalize_currency(don.get("currency"), don_currency)
                    don_amount = float(don["amount"])
                cur.execute("UPDATE donations SET payment_status='refunded' WHERE id=%s", (donation_id,))

            if campaign:
                camp_currency = cur_helper.normalize_currency(campaign.get("currency"), Config.DEFAULT_CURRENCY)
                credit_to_deduct = cur_helper.convert_amount(don_amount, don_currency, camp_currency)
                cur.execute(
                    "UPDATE campaigns SET current_amount = GREATEST(0, current_amount - %s) WHERE id=%s",
                    (credit_to_deduct, campaign_id),
                )

            cur.execute(
                """UPDATE payment_transactions
                   SET status='refunded', provider_refund_id=COALESCE(%s, provider_refund_id), failure_reason=%s
                   WHERE id=%s""",
                (refund_id, clean_reason, ptx["id"]),
            )

            amt_formatted = cur_helper.format_inr(cur_helper.to_inr(don_amount, don_currency))
            cur.execute(
                """INSERT INTO notifications (user_id, title, message, type)
                   VALUES (%s,%s,%s,'info')""",
                (
                    ptx["user_id"],
                    "Donation refunded",
                    f"Your {amt_formatted} donation to \"{(campaign or {}).get('title', 'Campaign')}\" "
                    f"has been refunded and removed from campaign totals.",
                ),
            )
            if campaign and campaign["creator_id"] != ptx["user_id"]:
                cur.execute(
                    """INSERT INTO notifications (user_id, title, message, type)
                       VALUES (%s,%s,%s,'warning')""",
                    (
                        campaign["creator_id"],
                        "Donation refunded",
                        f"A {amt_formatted} donation to \"{campaign['title']}\" was refunded "
                        f"and deducted from the campaign balance.",
                    ),
                )
            conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    return 200, {
        "refunded": True,
        "payment_id": ptx["id"],
        "donation_id": donation_id,
        "refund_id": refund_id,
        "status": "refunded",
        "deducted_amount": credit_to_deduct,
    }


@payments_bp.route("/webhook", methods=["POST"])
def payment_provider_webhook():
    """Verify Razorpay (X-Razorpay-Signature) or custom HMAC (X-Payment-Signature) webhooks."""
    fr.ensure_fraud_schema()
    cur_helper.ensure_currency_schema()
    pg.ensure_payment_schema()

    raw_body = request.get_data() or b""
    rzp_sig = request.headers.get("X-Razorpay-Signature")
    custom_sig = request.headers.get("X-Payment-Signature")

    if rzp_sig is not None:
        ok, err_msg, status_code = pg.verify_razorpay_webhook_signature(raw_body, rzp_sig)
    elif custom_sig is not None:
        ok, err_msg, status_code = fr.verify_webhook_signature(raw_body, custom_sig)
    else:
        return jsonify({"error": "Missing payment-provider signature."}), 401

    if not ok:
        return jsonify({"error": err_msg}), status_code

    try:
        raw_json = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return jsonify({"error": "Invalid JSON webhook payload."}), 400

    evt = _extract_safe_webhook_fields(raw_json)
    event_id = evt.get("event_id")
    event_type = evt.get("event_type")
    if not event_id or not event_type:
        return jsonify({"error": "Webhook event_id and event_type are required."}), 400

    evt_currency = evt.get("currency") or Config.PAYMENT_CURRENCY
    if evt_currency not in cur_helper.SUPPORTED_CURRENCIES:
        return jsonify({"error": f"Unsupported payment currency '{evt_currency}'. Expected {Config.PAYMENT_CURRENCY}."}), 400

    existing = query_db(
        "SELECT id FROM fraud_risk_events WHERE provider_event_id=%s",
        (event_id,),
        one=True,
    )
    if existing:
        return jsonify({"received": True, "duplicate": True, "event_id": event_id}), 200

    user_id = _to_int(evt.get("user_id"))
    donation_id = _to_int(evt.get("donation_id"))
    provider_order_id = evt.get("provider_order_id")
    provider_payment_id = evt.get("provider_payment_id")

    if event_type in ("payment.captured", "payment.authorized", "order.paid"):
        if not provider_order_id or not provider_payment_id:
            return jsonify({"error": "order_id and payment_id are required for capture events."}), 400
        if event_type == "payment.authorized" and evt.get("amount_paise") is not None:
            try:
                pg.capture_provider_payment(provider_payment_id, int(evt["amount_paise"]), evt_currency)
            except pg.PaymentGatewayError as exc:
                return jsonify({"error": exc.message, "code": exc.code}), exc.status_code

        code, body = finalize_verified_payment(
            order_id=provider_order_id,
            provider_payment_id=provider_payment_id,
            payment_method=evt.get("payment_method"),
            verified_amount_paise=evt.get("amount_paise"),
            verified_currency=evt_currency,
        )
        fr.record_risk_event(
            entity_type="payment",
            entity_id=body.get("payment_id") or 0,
            user_id=user_id,
            event_type="payment_verified",
            risk_level="Low",
            reason_codes=[event_type.upper().replace(".", "_")],
            review_status="info",
            provider_event_id=event_id,
        )
        return jsonify({
            "received": True,
            "verified": True,
            "event_type": event_type,
            "currency": evt_currency,
            "payment_currency": Config.PAYMENT_CURRENCY,
            "payment_result": body,
        }), 200 if code in (200, 201) else code

    if event_type == "payment.failed":
        if provider_order_id:
            code, fail_res = _mark_order_failed(
                order_id=provider_order_id,
                provider_payment_id=provider_payment_id,
                reason=evt.get("failure_reason"),
                provider_event_id=event_id,
            )
            if code == 200:
                return jsonify({
                    "received": True,
                    "verified": True,
                    "event_type": event_type,
                    "currency": evt_currency,
                    "payment_currency": Config.PAYMENT_CURRENCY,
                    "order_id": provider_order_id,
                    "status": "failed",
                    "failure_count_1h": fail_res["failure_count_1h"],
                    "flagged_for_review": fail_res["flagged_for_review"],
                    "reason_codes": ["REPEATED_PAYMENT_FAILURES"] if fail_res["flagged_for_review"] else ["PAYMENT_ATTEMPT_FAILED"],
                }), 200
            if code != 404:
                return jsonify(fail_res), code

        if not user_id:
            return jsonify({"error": "user_id is required for payment.failed events."}), 400

        failure_count, flagged = _record_failure_signal(
            None, user_id, donation_id or user_id, evt.get("failure_reason"), provider_event_id=event_id
        )
        return jsonify({
            "received": True,
            "verified": True,
            "event_type": event_type,
            "currency": evt_currency,
            "payment_currency": Config.PAYMENT_CURRENCY,
            "failure_count_1h": failure_count,
            "flagged_for_review": flagged,
            "reason_codes": ["REPEATED_PAYMENT_FAILURES"] if flagged else ["PAYMENT_ATTEMPT_FAILED"],
        }), 200

    if event_type in ("refund.created", "refund.processed"):
        if not provider_payment_id:
            return jsonify({"error": "payment_id is required for refund events."}), 400
        code, ref_res = process_payment_refund(
            provider_payment_id=provider_payment_id,
            refund_id=evt.get("provider_refund_id"),
            refund_reason=evt.get("failure_reason") or "Refunded via Razorpay webhook",
        )
        if code == 200:
            fr.record_risk_event(
                entity_type="payment",
                entity_id=ref_res.get("payment_id") or 0,
                user_id=user_id,
                event_type="refund_processed",
                risk_level="Low",
                reason_codes=["PAYMENT_REFUNDED"],
                review_status="info",
                provider_event_id=event_id,
            )
            return jsonify({
                "received": True,
                "verified": True,
                "event_type": event_type,
                "currency": evt_currency,
                "payment_currency": Config.PAYMENT_CURRENCY,
                **ref_res,
            }), 200
        return jsonify(ref_res), code

    if event_type in ("charge.dispute.created", "payment.dispute.created"):
        if not donation_id and provider_payment_id:
            d_row = query_db("SELECT id FROM donations WHERE provider_payment_id=%s", (provider_payment_id,), one=True)
            if d_row:
                donation_id = d_row["id"]
        if not donation_id:
            return jsonify({"error": "donation_id is required for verified dispute events."}), 400

        donation = query_db("SELECT * FROM donations WHERE id=%s", (donation_id,), one=True)
        if not donation:
            return jsonify({"error": "Referenced donation not found."}), 404

        donor_id = user_id or donation["donor_id"]
        reasons = fr.parse_reason_codes(donation.get("risk_reasons"))
        if "VERIFIED_PAYMENT_DISPUTE" not in reasons:
            reasons.append("VERIFIED_PAYMENT_DISPUTE")
        reasons_json = fr.serialize_reason_codes(reasons)

        query_db(
            """UPDATE donations
               SET is_suspicious=1, risk_level='High', risk_reasons=%s, review_status='pending_review'
               WHERE id=%s""",
            (reasons_json, donation_id),
            commit=True,
        )
        fr.record_risk_event(
            entity_type="donation",
            entity_id=donation_id,
            user_id=donor_id,
            event_type="payment_dispute",
            risk_level="High",
            reason_codes=["VERIFIED_PAYMENT_DISPUTE"],
            review_status="pending_review",
            provider_event_id=event_id,
        )
        fr.notify_admins(
            "Fraud Alert (High Risk): Verified payment dispute",
            f"Verified payment-provider dispute on Donation #{donation_id} "
            f"(reason: VERIFIED_PAYMENT_DISPUTE). Queued for administrator review.",
            ntype="warning",
        )
        query_db(
            """INSERT INTO notifications (user_id, title, message, type)
               VALUES (%s,%s,%s,'warning')""",
            (
                donor_id,
                "Donation under review",
                f"A verified payment dispute was reported for Donation #{donation_id}. "
                "Our team is reviewing it; contact support if this was unexpected.",
            ),
            commit=True,
        )
        donation_currency = cur_helper.normalize_currency(donation.get("currency"), evt_currency)
        return jsonify({
            "received": True,
            "verified": True,
            "event_type": event_type,
            "donation_id": donation_id,
            "currency": donation_currency,
            "payment_currency": Config.PAYMENT_CURRENCY,
            "flagged_for_review": True,
            "reason_codes": reasons,
        }), 200

    if event_type in ("charge.dispute.closed", "payment.dispute.closed"):
        fr.record_risk_event(
            entity_type="donation" if donation_id else "payment",
            entity_id=donation_id or (user_id or 0),
            user_id=user_id,
            event_type="dispute_closed",
            risk_level="Low",
            reason_codes=["DISPUTE_CLOSED_" + (evt.get("outcome") or "RESOLVED").upper()],
            review_status="info",
            provider_event_id=event_id,
        )
        return jsonify({"received": True, "verified": True, "event_type": event_type}), 200

    return jsonify({"received": True, "verified": True, "ignored_event_type": event_type}), 200
