# routes/donations.py - Donation processing: ML anomaly check -> MySQL ->
# blockchain -> tx_hash update. Donations are auto-rejected once a campaign's
# goal has already been reached (matches the report's "smart donation control").

from datetime import datetime, timedelta
from flask import Blueprint, request, session, jsonify

from db import query_db
from utils.decorators import login_required
from ml_model import detector
from blockchain import blockchain
from config import Config

donations_bp = Blueprint("donations", __name__)


@donations_bp.route("/api/campaigns/<int:campaign_id>/donate", methods=["POST"])
@login_required
def donate(campaign_id):
    data = request.get_json(force=True) or {}
    try:
        amount = float(data.get("amount"))
        if amount <= 0:
            raise ValueError
    except (TypeError, ValueError):
        return jsonify({"error": "Invalid donation amount."}), 400

    campaign = query_db("SELECT * FROM campaigns WHERE id=%s", (campaign_id,), one=True)
    if not campaign:
        return jsonify({"error": "Campaign not found."}), 404
    if campaign["status"] != "approved" or not campaign["is_active"]:
        return jsonify({"error": "This campaign is not currently accepting donations."}), 400

    # Smart donation control: stop accepting donations once the goal is met.
    if float(campaign["current_amount"]) >= float(campaign["goal_amount"]):
        return jsonify({"error": "This campaign has already reached its funding goal."}), 400

    user_id = session["user_id"]
    now = datetime.now()

    # ── ML anomaly detection ──
    one_hour_ago = now - timedelta(hours=1)
    recent = query_db(
        "SELECT COUNT(*) AS cnt FROM donations WHERE donor_id=%s AND donated_at >= %s",
        (user_id, one_hour_ago), one=True,
    )
    frequency = int(recent["cnt"]) if recent else 0
    is_suspicious, anomaly_score = detector.predict(amount, frequency, now.hour)

    donation_id = query_db(
        """INSERT INTO donations (amount, campaign_id, donor_id, is_suspicious, anomaly_score, tx_hash)
           VALUES (%s,%s,%s,%s,%s,'')""",
        (amount, campaign_id, user_id, int(is_suspicious), anomaly_score), commit=True,
    )

    query_db("UPDATE campaigns SET current_amount = current_amount + %s WHERE id=%s",
              (amount, campaign_id), commit=True)

    # ── Blockchain ──
    result = blockchain.store_donation(
        donation_id=donation_id, campaign_title=campaign["title"],
        amount=amount, anomaly_score=anomaly_score, is_suspicious=is_suspicious,
    )
    tx_hash = result.get("tx_hash") or ""
    if tx_hash:
        query_db("UPDATE donations SET tx_hash=%s WHERE id=%s", (tx_hash, donation_id), commit=True)

    updated_campaign = query_db("SELECT * FROM campaigns WHERE id=%s", (campaign_id,), one=True)
    goal_reached = float(updated_campaign["current_amount"]) >= float(updated_campaign["goal_amount"])

    return jsonify({
        "message": "Donation accepted." if not is_suspicious else "Donation flagged for review.",
        "donation_id": donation_id,
        "is_suspicious": is_suspicious,
        "anomaly_score": anomaly_score,
        "blockchain": {
            "success": result.get("success", False),
            "tx_hash": tx_hash,
            "error": result.get("error"),
            "etherscan_url": f"{Config.ETHERSCAN_BASE_URL}{tx_hash}" if tx_hash else None,
        },
        "campaign_current_amount": float(updated_campaign["current_amount"]),
        "goal_reached": goal_reached,
    }), 201


@donations_bp.route("/api/donations/mine", methods=["GET"])
@login_required
def my_donations():
    rows = query_db(
        """SELECT d.*, c.title AS campaign_title, c.id AS campaign_id
           FROM donations d JOIN campaigns c ON d.campaign_id = c.id
           WHERE d.donor_id=%s ORDER BY d.donated_at DESC""",
        (session["user_id"],),
    )
    for r in rows:
        r["amount"] = float(r["amount"])
    return jsonify(rows)


@donations_bp.route("/api/stats", methods=["GET"])
@login_required
def api_stats():
    donations = query_db(
        "SELECT amount, donated_at, is_suspicious, tx_hash FROM donations WHERE donor_id=%s",
        (session["user_id"],),
    )
    return jsonify([{
        "amount": float(d["amount"]),
        "date": d["donated_at"].strftime("%Y-%m-%d"),
        "suspicious": bool(d["is_suspicious"]),
        "tx_hash": d["tx_hash"] or "",
    } for d in donations])


@donations_bp.route("/api/blockchain-status", methods=["GET"])
def api_blockchain_status():
    stats = blockchain.get_chain_stats()
    return jsonify({
        "connected": blockchain.connected,
        "network": stats.get("network", "Not configured"),
        "block": stats.get("block", 0),
        "total_txns": stats.get("total", 0),
    })
