# routes/campaigns.py - Campaign creation/browsing with admin-approval workflow.

from flask import Blueprint, request, session, jsonify
from db import query_db
from config import Config
from utils.decorators import login_required
import fraud_risk as fr
import currency as cur_helper
import payment_gateway as pg

campaigns_bp = Blueprint("campaigns", __name__, url_prefix="/api/campaigns")


def _with_progress(c):
    cur_helper.enrich_campaign_amounts(c)
    goal = float(c["goal_amount"])
    current = float(c["current_amount"])
    progress = min(100, round((current / goal) * 100, 1)) if goal > 0 else 0
    c["progress"] = progress
    c["is_funded"] = current >= goal
    return c


def _validate_campaign_input(data):
    title = (data.get("title") or "").strip()
    description = (data.get("description") or "").strip()
    raw_goal = data.get("goal_amount")

    if not title or not description or raw_goal in (None, ""):
        return None, "Title, description and goal amount are required."
    if len(title) < 3 or len(title) > 150:
        return None, "Campaign title must be between 3 and 150 characters."
    if len(description) < 10:
        return None, "Campaign description must be at least 10 characters."
    try:
        goal_amount = round(float(raw_goal), 2)
        if goal_amount < 100 or goal_amount > 10_000_000:
            raise ValueError
    except (TypeError, ValueError):
        return None, "Goal amount must be between ₹100 and ₹1,00,00,000."
    return (title, description, goal_amount), None


@campaigns_bp.route("", methods=["GET"])
def list_campaigns():
    """Public: only approved + active campaigns, with optional search/filter/sort."""
    cur_helper.ensure_currency_schema()
    q = (request.args.get("q") or "").strip()
    filter_mode = (request.args.get("filter") or "all").strip().lower()
    sort_mode = (request.args.get("sort") or "newest").strip().lower()

    where = ["c.status='approved'", "c.is_active=TRUE"]
    params = []

    if q:
        like = f"%{q}%"
        where.append("(c.title LIKE %s OR c.description LIKE %s OR u.username LIKE %s)")
        params.extend([like, like, like])

    if filter_mode == "active":
        where.append("c.current_amount < c.goal_amount")
    elif filter_mode == "funded":
        where.append("c.current_amount >= c.goal_amount")

    if sort_mode == "funded":
        order_by = "CASE WHEN c.currency='USD' THEN c.current_amount * %s ELSE c.current_amount END DESC, c.created_at DESC"
        params.append(Config.USD_TO_INR_RATE)
    elif sort_mode == "goal":
        order_by = "(c.current_amount / NULLIF(c.goal_amount, 0)) DESC, c.created_at DESC"
    else:
        order_by = "c.created_at DESC"

    rows = query_db(
        f"""SELECT c.*, u.username AS creator_name,
            (SELECT COUNT(*) FROM donations WHERE campaign_id=c.id AND COALESCE(payment_status,'paid')='paid') AS donation_count
            FROM campaigns c JOIN users u ON c.creator_id = u.id
            WHERE {' AND '.join(where)}
            ORDER BY {order_by}""",
        tuple(params),
    )
    return jsonify([_with_progress(r) for r in rows])


@campaigns_bp.route("/<int:campaign_id>", methods=["GET"])
def campaign_detail(campaign_id):
    cur_helper.ensure_currency_schema()
    pg.ensure_payment_schema()
    campaign = query_db(
        """SELECT c.*, u.username AS creator_name,
           (SELECT COUNT(*) FROM donations WHERE campaign_id=c.id AND COALESCE(payment_status,'paid')='paid') AS donation_count
           FROM campaigns c JOIN users u ON c.creator_id = u.id
           WHERE c.id=%s""",
        (campaign_id,), one=True,
    )
    if not campaign:
        return jsonify({"error": "Campaign not found."}), 404

    is_public = campaign["status"] == "approved" and bool(campaign["is_active"])
    is_owner = session.get("user_id") == campaign["creator_id"]
    is_admin = bool(session.get("is_admin"))
    if not is_public and not is_owner and not is_admin:
        return jsonify({"error": "Campaign not found."}), 404

    donations = query_db(
        """SELECT d.id, d.amount, d.currency, d.payment_method, d.payment_status, d.donated_at,
                  d.tx_hash, d.is_suspicious, u.username AS donor_name
           FROM donations d JOIN users u ON d.donor_id = u.id
           WHERE d.campaign_id=%s AND COALESCE(d.payment_status,'paid')='paid'
           ORDER BY d.donated_at DESC LIMIT 25""",
        (campaign_id,),
    )
    for d in donations:
        cur_helper.enrich_donation_amounts(d)
        d["payment_method"] = d.get("payment_method") or "legacy"
        d["payment_status"] = d.get("payment_status") or "paid"

    return jsonify({
        "campaign": _with_progress(campaign),
        "donations": donations,
        "etherscan_base": Config.ETHERSCAN_BASE_URL,
    })


def _require_complete_profile():
    user = query_db("SELECT profile_complete, is_admin FROM users WHERE id=%s", (session["user_id"],), one=True)
    if not user:
        return jsonify({"error": "Authentication required."}), 401
    if not user.get("profile_complete") and not user.get("is_admin"):
        return jsonify({
            "error": "Please complete your profile details in the Dashboard before creating or updating campaigns.",
            "code": "profile_incomplete",
        }), 403
    return None


@campaigns_bp.route("", methods=["POST"])
@login_required
def create_campaign():
    fr.ensure_fraud_schema()
    cur_helper.ensure_currency_schema()
    gate_err = _require_complete_profile()
    if gate_err:
        return gate_err
    data = request.get_json(force=True) or {}
    parsed, err = _validate_campaign_input(data)
    if err:
        return jsonify({"error": err}), 400
    title, description, goal_amount = parsed
    campaign_currency = cur_helper.normalize_currency(Config.DEFAULT_CURRENCY, "INR")

    campaign_id = query_db(
        """INSERT INTO campaigns (title, description, goal_amount, currency, creator_id, status)
           VALUES (%s,%s,%s,%s,%s,'pending')""",
        (title, description, goal_amount, campaign_currency, session["user_id"]), commit=True,
    )
    flagged, _ = fr.record_campaign_change_signal(session["user_id"], campaign_id, "CAMPAIGN_CREATED")
    return jsonify({
        "message": "Campaign submitted for admin review.",
        "campaign_id": campaign_id,
        "currency": campaign_currency,
        "risk_flagged": flagged,
    }), 201


@campaigns_bp.route("/<int:campaign_id>", methods=["PUT"])
@login_required
def update_campaign(campaign_id):
    fr.ensure_fraud_schema()
    gate_err = _require_complete_profile()
    if gate_err:
        return gate_err
    campaign = query_db("SELECT * FROM campaigns WHERE id=%s", (campaign_id,), one=True)
    if not campaign:
        return jsonify({"error": "Campaign not found."}), 404
    if campaign["creator_id"] != session["user_id"] and not session.get("is_admin"):
        return jsonify({"error": "You can only edit your own campaigns."}), 403
    if campaign["status"] == "approved":
        return jsonify({"error": "Approved campaigns cannot be edited after going live."}), 400

    data = request.get_json(force=True) or {}
    parsed, err = _validate_campaign_input(data)
    if err:
        return jsonify({"error": err}), 400
    title, description, goal_amount = parsed

    query_db(
        """UPDATE campaigns
           SET title=%s, description=%s, goal_amount=%s, status='pending', reviewed_at=NULL
           WHERE id=%s""",
        (title, description, goal_amount, campaign_id), commit=True,
    )
    flagged, _ = fr.record_campaign_change_signal(session["user_id"], campaign_id, "CAMPAIGN_UPDATED")
    return jsonify({
        "message": "Campaign updated and resubmitted for admin review.",
        "risk_flagged": flagged,
    })


@campaigns_bp.route("/<int:campaign_id>", methods=["DELETE"])
@login_required
def delete_campaign(campaign_id):
    campaign = query_db(
        """SELECT c.*, (SELECT COUNT(*) FROM donations WHERE campaign_id=c.id) AS donation_count
           FROM campaigns c WHERE c.id=%s""",
        (campaign_id,), one=True,
    )
    if not campaign:
        return jsonify({"error": "Campaign not found."}), 404
    if campaign["creator_id"] != session["user_id"] and not session.get("is_admin"):
        return jsonify({"error": "You can only delete your own campaigns."}), 403
    if campaign["donation_count"] > 0:
        return jsonify({"error": "Campaigns with existing donations cannot be deleted."}), 400

    query_db("DELETE FROM campaigns WHERE id=%s", (campaign_id,), commit=True)
    return jsonify({"message": "Campaign deleted."})


@campaigns_bp.route("/mine", methods=["GET"])
@login_required
def my_campaigns():
    cur_helper.ensure_currency_schema()
    pg.ensure_payment_schema()
    rows = query_db(
        """SELECT *, (SELECT COUNT(*) FROM donations WHERE campaign_id=campaigns.id AND COALESCE(payment_status,'paid')='paid') AS donation_count
           FROM campaigns WHERE creator_id=%s ORDER BY created_at DESC""",
        (session["user_id"],),
    )
    return jsonify([_with_progress(r) for r in rows])
