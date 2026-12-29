# routes/campaigns.py - Campaign creation/browsing with admin-approval workflow.

import json
import math
from datetime import datetime, timezone
from flask import Blueprint, current_app, request, session, jsonify
from db import get_db, query_db
from config import Config
from utils.decorators import login_required, validate_flask_live_session
import fraud_risk as fr
import currency as cur_helper
import payment_gateway as pg
import transparency as tp_helper
import v2_sync

campaigns_bp = Blueprint("campaigns", __name__, url_prefix="/api/campaigns")
_CAMPAIGN_AUDIT_SCHEMA_READY = False
_CAMPAIGN_TRANSPARENCY_SCHEMA_READY = False
_CAMPAIGN_ARCHIVE_SCHEMA_READY = False


def _ensure_campaign_archive_schema():
    """Idempotently add archived_at and anonymized_at columns on live MySQL if missing."""
    global _CAMPAIGN_ARCHIVE_SCHEMA_READY
    try:
        if current_app.config.get("TESTING"):
            return
    except RuntimeError:
        pass
    if _CAMPAIGN_ARCHIVE_SCHEMA_READY:
        return

    conn = None
    try:
        conn = get_db()
        with conn.cursor() as cur:
            cur.execute("SHOW COLUMNS FROM campaigns LIKE 'archived_at'")
            if not cur.fetchone():
                cur.execute("ALTER TABLE campaigns ADD COLUMN archived_at TIMESTAMP NULL")
            cur.execute("SHOW COLUMNS FROM campaigns LIKE 'anonymized_at'")
            if not cur.fetchone():
                cur.execute("ALTER TABLE campaigns ADD COLUMN anonymized_at TIMESTAMP NULL")
        conn.commit()
        _CAMPAIGN_ARCHIVE_SCHEMA_READY = True
    except Exception:
        if conn is not None:
            try:
                conn.rollback()
            except Exception:
                pass
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def _ensure_campaign_transparency_schema():
    """Idempotently add transparency_plan_json column on live MySQL if missing."""
    global _CAMPAIGN_TRANSPARENCY_SCHEMA_READY
    try:
        if current_app.config.get("TESTING"):
            return
    except RuntimeError:
        pass
    if _CAMPAIGN_TRANSPARENCY_SCHEMA_READY:
        return

    conn = None
    try:
        conn = get_db()
        with conn.cursor() as cur:
            cur.execute("SHOW COLUMNS FROM campaigns LIKE 'transparency_plan_json'")
            if not cur.fetchone():
                cur.execute("ALTER TABLE campaigns ADD COLUMN transparency_plan_json LONGTEXT NULL")
        conn.commit()
        _CAMPAIGN_TRANSPARENCY_SCHEMA_READY = True
    except Exception:
        if conn is not None:
            try:
                conn.rollback()
            except Exception:
                pass
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def _ensure_campaign_audit_schema():
    """Idempotently ensure the audit_logs table exists on MySQL before writing campaign audit trails."""
    global _CAMPAIGN_AUDIT_SCHEMA_READY
    try:
        if current_app.config.get("TESTING"):
            return
    except RuntimeError:
        pass
    if _CAMPAIGN_AUDIT_SCHEMA_READY:
        return

    conn = None
    try:
        conn = get_db()
        with conn.cursor() as cur:
            cur.execute(
                """CREATE TABLE IF NOT EXISTS audit_logs (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    actor_id INT NULL,
                    actor_role VARCHAR(30) NOT NULL,
                    action VARCHAR(80) NOT NULL,
                    entity_type VARCHAR(40) NOT NULL,
                    entity_id INT NULL,
                    details_json TEXT NULL,
                    request_id VARCHAR(64) NULL,
                    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
                ) ENGINE=InnoDB"""
            )
        conn.commit()
        _CAMPAIGN_AUDIT_SCHEMA_READY = True
    except Exception:
        if conn is not None:
            try:
                conn.rollback()
            except Exception:
                pass
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def enrich_campaign_permissions(c):
    """Attach normalized financial/blockchain reference counts and delete/archive eligibility flags."""
    paid_donations = int(c.get("donation_count") or 0)
    total_donations = int(c.get("total_donation_count") or paid_donations)
    payment_count = int(c.get("payment_count") or 0)
    refund_count = int(c.get("refund_count") or 0)
    dispute_count = int(c.get("dispute_count") or 0)
    document_count = int(c.get("document_count") or 0)
    verified_document_count = int(c.get("verified_document_count") or 0)
    blockchain_count = int(c.get("blockchain_count") or c.get("blockchain_tx_count") or 0)
    has_history = bool(
        total_donations > 0
        or payment_count > 0
        or refund_count > 0
        or dispute_count > 0
        or verified_document_count > 0
        or blockchain_count > 0
    )
    is_active = bool(c.get("is_active", True))
    is_anonymized = bool(c.get("anonymized_at"))

    c["donation_count"] = paid_donations
    c["total_donation_count"] = total_donations
    c["payment_count"] = payment_count
    c["refund_count"] = refund_count
    c["dispute_count"] = dispute_count
    c["document_count"] = document_count
    c["verified_document_count"] = verified_document_count
    c["blockchain_count"] = blockchain_count
    c["has_financial_history"] = has_history
    c["is_archived"] = not is_active
    c["can_delete"] = not has_history
    c["can_archive"] = has_history and is_active
    c["can_permanent_delete"] = (not is_active) and (not has_history)
    c["can_anonymize"] = (not is_active) and has_history and (not is_anonymized)
    c["is_anonymized"] = is_anonymized
    if is_anonymized:
        if "creator_name" in c:
            c["creator_name"] = "Creator anonymized"
        if "creator_username" in c:
            c["creator_username"] = "Creator anonymized"
    if "transparency_plan" not in c or c.get("transparency_plan") is None:
        c["transparency_plan"] = tp_helper.parse_transparency_plan(c.get("transparency_plan_json"))
    return c


def _with_progress(c):
    cur_helper.enrich_campaign_amounts(c)
    goal = float(c["goal_amount"])
    current = float(c["current_amount"])
    progress = min(100, round((current / goal) * 100, 1)) if goal > 0 else 0
    c["progress"] = progress
    c["is_funded"] = current >= goal
    return enrich_campaign_permissions(c)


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
        goal_num = float(raw_goal)
        if not math.isfinite(goal_num):
            raise ValueError
        goal_amount = round(goal_num, 2)
        if goal_amount < 100 or goal_amount > 10_000_000:
            raise ValueError
    except (TypeError, ValueError):
        return None, "Goal amount must be between ₹100 and ₹1,00,00,000."
    return (title, description, goal_amount), None


@campaigns_bp.route("", methods=["GET"])
def list_campaigns():
    """Public: only approved + active campaigns, with optional search/filter/sort."""
    cur_helper.ensure_currency_schema()
    pg.ensure_payment_schema()
    _ensure_campaign_archive_schema()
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
           (SELECT COUNT(*) FROM donations WHERE campaign_id=c.id AND COALESCE(payment_status,'paid')='paid') AS donation_count,
           (SELECT COUNT(*) FROM donations WHERE campaign_id=c.id) AS total_donation_count,
           (SELECT COUNT(*) FROM payment_transactions WHERE campaign_id=c.id) AS payment_count,
           (SELECT COUNT(*) FROM donations WHERE campaign_id=c.id AND tx_hash IS NOT NULL AND TRIM(tx_hash) != '') AS blockchain_tx_count
           FROM campaigns c JOIN users u ON c.creator_id = u.id
           WHERE c.id=%s""",
        (campaign_id,), one=True,
    )
    if not campaign:
        return jsonify({"error": "Campaign not found."}), 404

    is_public = campaign["status"] == "approved" and bool(campaign["is_active"])
    live_user = None
    if session.get("user_id"):
        live_user, _ = validate_flask_live_session()
    is_owner = bool(live_user and int(live_user["id"]) == int(campaign["creator_id"]))
    is_admin = bool(live_user and live_user.get("is_admin"))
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
    _ensure_campaign_transparency_schema()
    gate_err = _require_complete_profile()
    if gate_err:
        return gate_err
    data = request.get_json(force=True) or {}
    parsed, err = _validate_campaign_input(data)
    if err:
        return jsonify({"error": err}), 400
    title, description, goal_amount = parsed
    plan_dict, plan_json, plan_err = tp_helper.validate_transparency_plan(data.get("transparency_plan"), goal_amount)
    if plan_err:
        return jsonify({"error": plan_err}), 400
    campaign_currency = cur_helper.normalize_currency(Config.DEFAULT_CURRENCY, "INR")

    campaign_id = query_db(
        """INSERT INTO campaigns (title, description, goal_amount, currency, creator_id, status, transparency_plan_json)
           VALUES (%s,%s,%s,%s,%s,'pending',%s)""",
        (title, description, goal_amount, campaign_currency, session["user_id"], plan_json), commit=True,
    )
    flagged, _ = fr.record_campaign_change_signal(session["user_id"], campaign_id, "CAMPAIGN_CREATED")
    v2_sync.sync_campaign_to_v2(campaign_id)
    return jsonify({
        "message": "Campaign submitted for admin review.",
        "campaign_id": campaign_id,
        "currency": campaign_currency,
        "risk_flagged": flagged,
        "transparency_plan": plan_dict,
    }), 201


@campaigns_bp.route("/<int:campaign_id>", methods=["PUT"])
@login_required
def update_campaign(campaign_id):
    fr.ensure_fraud_schema()
    _ensure_campaign_transparency_schema()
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
    plan_dict, plan_json, plan_err = tp_helper.validate_transparency_plan(data.get("transparency_plan"), goal_amount)
    if plan_err:
        return jsonify({"error": plan_err}), 400

    query_db(
        """UPDATE campaigns
           SET title=%s, description=%s, goal_amount=%s, status='pending', reviewed_at=NULL, transparency_plan_json=%s
           WHERE id=%s""",
        (title, description, goal_amount, plan_json, campaign_id), commit=True,
    )
    flagged, _ = fr.record_campaign_change_signal(session["user_id"], campaign_id, "CAMPAIGN_UPDATED")
    v2_sync.sync_campaign_to_v2(campaign_id)
    return jsonify({
        "message": "Campaign updated and resubmitted for admin review.",
        "risk_flagged": flagged,
        "transparency_plan": plan_dict,
    })


@campaigns_bp.route("/mine", methods=["GET"])
@login_required
def my_campaigns():
    cur_helper.ensure_currency_schema()
    pg.ensure_payment_schema()
    fr.ensure_fraud_schema()
    _ensure_campaign_archive_schema()
    rows = query_db(
        """SELECT c.*,
           (SELECT COUNT(*) FROM donations WHERE campaign_id=c.id AND COALESCE(payment_status,'paid')='paid') AS donation_count,
           (SELECT COUNT(*) FROM donations WHERE campaign_id=c.id) AS total_donation_count,
           (SELECT COUNT(*) FROM payment_transactions WHERE campaign_id=c.id) AS payment_count,
           (SELECT COUNT(*) FROM donations WHERE campaign_id=c.id AND COALESCE(payment_status,'paid')='refunded') AS refund_count,
           (SELECT COUNT(*) FROM fraud_risk_events WHERE entity_type='campaign' AND entity_id=c.id AND event_type='payment_dispute') AS dispute_count,
           (SELECT COUNT(*) FROM donations WHERE campaign_id=c.id AND tx_hash IS NOT NULL AND TRIM(tx_hash) != '') AS blockchain_tx_count
           FROM campaigns c WHERE c.creator_id=%s ORDER BY c.created_at DESC""",
        (session["user_id"],),
    )
    for r in rows:
        try:
            v2_counts = v2_sync.count_v2_protected_references(r["id"])
            r["document_count"] = max(int(r.get("document_count") or 0), int(v2_counts.get("document_count") or 0))
            r["verified_document_count"] = max(
                int(r.get("verified_document_count") or 0),
                int(v2_counts.get("verified_document_count") or 0),
            )
            r["blockchain_count"] = max(
                int(r.get("blockchain_tx_count") or r.get("blockchain_count") or 0),
                int(v2_counts.get("blockchain_count") or 0),
            )
        except Exception:
            pass
    return jsonify([_with_progress(r) for r in rows])


def _count_blockchain_references(cur, campaign_id):
    """Count on-chain references in donations.tx_hash and optional blockchain_records table."""
    cur.execute(
        "SELECT COUNT(*) AS cnt FROM donations WHERE campaign_id=%s AND tx_hash IS NOT NULL AND TRIM(tx_hash) != ''",
        (campaign_id,),
    )
    tx_row = cur.fetchone() or {}
    tx_count = int(tx_row.get("cnt") or 0)

    record_count = 0
    try:
        cur.execute("SELECT COUNT(*) AS cnt FROM blockchain_records WHERE campaign_id=%s", (campaign_id,))
        rec_row = cur.fetchone() or {}
        record_count = int(rec_row.get("cnt") or 0)
    except Exception:
        # Pure MySQL deployments without v2 Alembic migrations may not have blockchain_records.
        record_count = 0
    return max(tx_count, record_count)


@campaigns_bp.route("/<raw_campaign_id>", methods=["DELETE"])
@login_required
def delete_campaign(raw_campaign_id):
    """Safely delete eligible empty campaigns or archive campaigns with financial/blockchain history."""
    if not str(raw_campaign_id).isdigit() or int(raw_campaign_id) <= 0:
        return jsonify({
            "error": "Invalid campaign ID. Campaign ID must be a positive integer.",
            "code": "invalid_campaign_id",
        }), 400
    campaign_id = int(raw_campaign_id)

    req_data = request.get_json(silent=True) or {}
    mode = str(request.args.get("mode") or req_data.get("mode") or "delete").strip().lower()
    if mode not in ("delete", "archive"):
        return jsonify({"error": "Invalid deletion mode. Use 'delete' or 'archive'.", "code": "invalid_mode"}), 400

    _ensure_campaign_audit_schema()
    pg.ensure_payment_schema()

    conn = None
    try:
        conn = get_db()
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM campaigns WHERE id=%s FOR UPDATE", (campaign_id,))
            campaign = cur.fetchone()
            if not campaign:
                conn.rollback()
                return jsonify({"error": "Campaign not found."}), 404

            actor_id = int(session["user_id"])
            is_owner = int(campaign["creator_id"]) == actor_id
            is_admin = bool(session.get("is_admin"))
            if not is_owner and not is_admin:
                conn.rollback()
                return jsonify({"error": "You can only delete your own campaigns."}), 403

            cur.execute("SELECT COUNT(*) AS cnt FROM donations WHERE campaign_id=%s", (campaign_id,))
            donation_count = int((cur.fetchone() or {}).get("cnt") or 0)

            try:
                cur.execute("SELECT COUNT(*) AS cnt FROM payment_transactions WHERE campaign_id=%s", (campaign_id,))
                payment_count = int((cur.fetchone() or {}).get("cnt") or 0)
            except Exception:
                payment_count = 0

            blockchain_count = _count_blockchain_references(cur, campaign_id)
            has_financial_history = bool(donation_count > 0 or payment_count > 0 or blockchain_count > 0)
            actor_role = "admin" if (is_admin and not is_owner) else ("admin" if is_admin else "owner")

            if mode == "archive":
                if not bool(campaign.get("is_active", True)):
                    conn.commit()
                    return jsonify({
                        "message": "Campaign is already archived.",
                        "action": "archived",
                        "campaign_id": campaign_id,
                        "is_active": False,
                        "preserved_donations": donation_count,
                        "preserved_payments": payment_count,
                        "preserved_blockchain_records": blockchain_count,
                    }), 200

                cur.execute("UPDATE campaigns SET is_active=0 WHERE id=%s", (campaign_id,))
                try:
                    cur.execute("UPDATE campaigns SET archived_at=COALESCE(archived_at, UTC_TIMESTAMP()) WHERE id=%s", (campaign_id,))
                except Exception:
                    pass
                details = json.dumps({
                    "title": campaign.get("title"),
                    "previous_status": campaign.get("status"),
                    "preserved_donations": donation_count,
                    "preserved_payments": payment_count,
                    "preserved_blockchain_records": blockchain_count,
                })
                cur.execute(
                    """INSERT INTO audit_logs (actor_id, actor_role, action, entity_type, entity_id, details_json)
                       VALUES (%s,%s,'CAMPAIGN_ARCHIVED','campaign',%s,%s)""",
                    (actor_id, actor_role, campaign_id, details),
                )
                if is_admin and not is_owner:
                    cur.execute(
                        """INSERT INTO notifications (user_id, title, message, type)
                           VALUES (%s,%s,%s,'info')""",
                        (
                            campaign["creator_id"],
                            "Campaign archived",
                            f"Your campaign \"{campaign['title']}\" was archived by an administrator. Existing donation and blockchain records remain preserved.",
                        ),
                    )
                conn.commit()
                v2_sync.sync_campaign_removed_in_v2(campaign_id, archived=True)
                return jsonify({
                    "message": "Campaign archived. Donations and blockchain records remain preserved.",
                    "action": "archived",
                    "campaign_id": campaign_id,
                    "is_active": False,
                    "preserved_donations": donation_count,
                    "preserved_payments": payment_count,
                    "preserved_blockchain_records": blockchain_count,
                }), 200

            if has_financial_history:
                conn.rollback()
                return jsonify({
                    "error": (
                        "Campaigns with existing donations, payment transactions, or blockchain records "
                        "cannot be permanently deleted. Archive the campaign instead to preserve history."
                    ),
                    "code": "campaign_has_financial_history",
                    "can_archive": True,
                    "donation_count": donation_count,
                    "payment_count": payment_count,
                    "blockchain_count": blockchain_count,
                }), 409

            details = json.dumps({
                "title": campaign.get("title"),
                "previous_status": campaign.get("status"),
                "preserved_donations": 0,
                "preserved_payments": 0,
                "preserved_blockchain_records": 0,
            })
            cur.execute(
                """INSERT INTO audit_logs (actor_id, actor_role, action, entity_type, entity_id, details_json)
                   VALUES (%s,%s,'CAMPAIGN_DELETED','campaign',%s,%s)""",
                (actor_id, actor_role, campaign_id, details),
            )
            if is_admin and not is_owner:
                cur.execute(
                    """INSERT INTO notifications (user_id, title, message, type)
                       VALUES (%s,%s,%s,'info')""",
                    (
                        campaign["creator_id"],
                        "Campaign deleted",
                        f"Your campaign \"{campaign['title']}\" was permanently removed by an administrator.",
                    ),
                )
            cur.execute("DELETE FROM campaigns WHERE id=%s", (campaign_id,))
        conn.commit()
        v2_sync.sync_campaign_removed_in_v2(campaign_id, archived=False)
        return jsonify({
            "message": "Campaign permanently deleted.",
            "action": "deleted",
            "campaign_id": campaign_id,
        }), 200
    except Exception:
        if conn is not None:
            try:
                conn.rollback()
            except Exception:
                pass
        current_app.logger.exception("Database error during campaign delete/archive for campaign_id=%s", campaign_id)
        return jsonify({
            "error": "Could not delete campaign right now due to a database error. No changes were saved.",
            "code": "database_error",
        }), 500
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
