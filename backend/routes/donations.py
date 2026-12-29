# routes/donations.py - Donation history, donor analytics, blockchain status,
# and signature-verified donation completion endpoint.
# Unverified direct browser donations without a valid gateway signature are rejected.

from flask import Blueprint, request, session, jsonify

from db import query_db
from utils.decorators import login_required
from blockchain import blockchain
from config import Config
import fraud_risk as fr
import currency as cur_helper
import payment_gateway as pg
from routes.payments import verify_and_finalize_order

donations_bp = Blueprint("donations", __name__)


@donations_bp.route("/api/campaigns/<int:campaign_id>/donate", methods=["POST"])
@login_required
def donate(campaign_id):
    """Complete a donation strictly after verifying a server-created Razorpay payment signature."""
    fr.ensure_fraud_schema()
    cur_helper.ensure_currency_schema()
    pg.ensure_payment_schema()

    data = request.get_json(force=True) or {}
    bad_fields = pg.contains_sensitive_payment_fields(data)
    if bad_fields:
        return jsonify({
            "error": "Raw card details, CVVs, or PINs must not be sent directly to the server.",
            "code": "sensitive_payment_data_rejected",
        }), 400

    order_id = str(data.get("razorpay_order_id") or data.get("order_id") or "").strip()
    payment_id = str(data.get("razorpay_payment_id") or data.get("payment_id") or "").strip()
    signature = str(data.get("razorpay_signature") or data.get("signature") or "").strip()

    if not order_id or not payment_id or not signature:
        return jsonify({
            "error": (
                "Payment gateway verification is required before recording a donation. "
                "Create a server order via /api/payments/create-order and complete verified checkout."
            ),
            "code": "payment_verification_required",
        }), 400

    status_code, body = verify_and_finalize_order(
        order_id=order_id,
        payment_id=payment_id,
        signature=signature,
        expected_user_id=session["user_id"],
        expected_campaign_id=campaign_id,
        payment_method=data.get("payment_method"),
    )
    return jsonify(body), status_code


@donations_bp.route("/api/donations/mine", methods=["GET"])
@login_required
def my_donations():
    cur_helper.ensure_currency_schema()
    pg.ensure_payment_schema()
    rows = query_db(
        """SELECT d.*, c.title AS campaign_title, c.id AS campaign_id
           FROM donations d JOIN campaigns c ON d.campaign_id = c.id
           WHERE d.donor_id=%s ORDER BY d.donated_at DESC""",
        (session["user_id"],),
    )
    for r in rows:
        cur_helper.enrich_donation_amounts(r)
        r["payment_method"] = r.get("payment_method") or "legacy"
        r["payment_status"] = r.get("payment_status") or "paid"
        r["reason_codes"] = fr.parse_reason_codes(r.get("risk_reasons"))
    return jsonify(rows)


@donations_bp.route("/api/stats", methods=["GET"])
@login_required
def api_stats():
    cur_helper.ensure_currency_schema()
    pg.ensure_payment_schema()
    donations = query_db(
        """SELECT amount, currency, donated_at, is_suspicious, tx_hash
           FROM donations
           WHERE donor_id=%s AND COALESCE(payment_status,'paid')='paid'
           ORDER BY donated_at ASC""",
        (session["user_id"],),
    )
    result = []
    for d in donations:
        cur = cur_helper.normalize_currency(d.get("currency"), Config.DEFAULT_CURRENCY)
        amt = float(d["amount"])
        result.append({
            "amount": cur_helper.to_inr(amt, cur),
            "original_amount": amt,
            "currency": cur,
            "date": d["donated_at"].strftime("%Y-%m-%d"),
            "suspicious": bool(d["is_suspicious"]),
            "tx_hash": d["tx_hash"] or "",
        })
    return jsonify(result)


@donations_bp.route("/api/blockchain-status", methods=["GET"])
def api_blockchain_status():
    stats = blockchain.get_chain_stats()
    return jsonify({
        "enabled": Config.BLOCKCHAIN_ENABLED,
        "connected": blockchain.connected,
        "network": stats.get("network", "Not configured"),
        "chain_id": stats.get("chain_id"),
        "block": stats.get("block", 0),
        "total_txns": stats.get("total", 0),
        "error": stats.get("error"),
    })


@donations_bp.route("/api/blockchain-health", methods=["GET"])
def api_blockchain_health():
    return jsonify({
        "enabled": Config.BLOCKCHAIN_ENABLED,
        **blockchain.get_health(),
    })
