# routes/campaigns.py - Campaign creation/browsing with admin-approval workflow.

from flask import Blueprint, request, session, jsonify
from db import query_db
from utils.decorators import login_required

campaigns_bp = Blueprint("campaigns", __name__, url_prefix="/api/campaigns")


def _with_progress(c):
    goal = float(c["goal_amount"])
    current = float(c["current_amount"])
    progress = min(100, round((current / goal) * 100, 1)) if goal > 0 else 0
    c["progress"] = progress
    c["is_funded"] = current >= goal
    c["goal_amount"] = goal
    c["current_amount"] = current
    return c


@campaigns_bp.route("", methods=["GET"])
def list_campaigns():
    """Public: only approved + active campaigns."""
    rows = query_db(
        """SELECT c.*, u.username AS creator_name,
           (SELECT COUNT(*) FROM donations WHERE campaign_id=c.id) AS donation_count
           FROM campaigns c JOIN users u ON c.creator_id = u.id
           WHERE c.status='approved' AND c.is_active=TRUE
           ORDER BY c.created_at DESC"""
    )
    return jsonify([_with_progress(r) for r in rows])


@campaigns_bp.route("/<int:campaign_id>", methods=["GET"])
def campaign_detail(campaign_id):
    campaign = query_db(
        """SELECT c.*, u.username AS creator_name
           FROM campaigns c JOIN users u ON c.creator_id = u.id
           WHERE c.id=%s""",
        (campaign_id,), one=True,
    )
    if not campaign:
        return jsonify({"error": "Campaign not found."}), 404

    donations = query_db(
        """SELECT d.id, d.amount, d.donated_at, d.tx_hash, d.is_suspicious, u.username AS donor_name
           FROM donations d JOIN users u ON d.donor_id = u.id
           WHERE d.campaign_id=%s ORDER BY d.donated_at DESC LIMIT 25""",
        (campaign_id,),
    )
    for d in donations:
        d["amount"] = float(d["amount"])

    return jsonify({"campaign": _with_progress(campaign), "donations": donations})


@campaigns_bp.route("", methods=["POST"])
@login_required
def create_campaign():
    data = request.get_json(force=True) or {}
    title = (data.get("title") or "").strip()
    description = (data.get("description") or "").strip()
    goal_amount = data.get("goal_amount")

    if not title or not description or not goal_amount:
        return jsonify({"error": "Title, description and goal amount are required."}), 400
    try:
        goal_amount = float(goal_amount)
        if goal_amount <= 0:
            raise ValueError
    except (TypeError, ValueError):
        return jsonify({"error": "Goal amount must be a positive number."}), 400

    campaign_id = query_db(
        """INSERT INTO campaigns (title, description, goal_amount, creator_id, status)
           VALUES (%s,%s,%s,%s,'pending')""",
        (title, description, goal_amount, session["user_id"]), commit=True,
    )
    return jsonify({
        "message": "Campaign submitted for admin review.",
        "campaign_id": campaign_id,
    }), 201


@campaigns_bp.route("/mine", methods=["GET"])
@login_required
def my_campaigns():
    rows = query_db(
        """SELECT *, (SELECT COUNT(*) FROM donations WHERE campaign_id=campaigns.id) AS donation_count
           FROM campaigns WHERE creator_id=%s ORDER BY created_at DESC""",
        (session["user_id"],),
    )
    return jsonify([_with_progress(r) for r in rows])
