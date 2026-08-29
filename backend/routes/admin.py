# routes/admin.py - Admin Management Panel API:
# campaign approval workflow, fraud monitoring, user/block management,
# keystroke Proof-of-Work logs, blockchain panel.

from flask import Blueprint, request, jsonify
from db import query_db
from utils.decorators import admin_required
from blockchain import blockchain
from config import Config

admin_bp = Blueprint("admin", __name__, url_prefix="/api/admin")


# ── Campaign approval workflow ──────────────────────────────────────

@admin_bp.route("/campaigns", methods=["GET"])
@admin_required
def all_campaigns():
    status = request.args.get("status")  # pending | approved | rejected | None(all)
    if status in ("pending", "approved", "rejected"):
        rows = query_db(
            """SELECT c.*, u.username AS creator_name FROM campaigns c
               JOIN users u ON c.creator_id = u.id
               WHERE c.status=%s ORDER BY c.created_at DESC""",
            (status,),
        )
    else:
        rows = query_db(
            """SELECT c.*, u.username AS creator_name FROM campaigns c
               JOIN users u ON c.creator_id = u.id ORDER BY c.created_at DESC"""
        )
    for r in rows:
        r["goal_amount"] = float(r["goal_amount"])
        r["current_amount"] = float(r["current_amount"])
    return jsonify(rows)


@admin_bp.route("/campaigns/<int:campaign_id>/approve", methods=["POST"])
@admin_required
def approve_campaign(campaign_id):
    campaign = query_db("SELECT * FROM campaigns WHERE id=%s", (campaign_id,), one=True)
    if not campaign:
        return jsonify({"error": "Campaign not found."}), 404
    query_db("UPDATE campaigns SET status='approved', reviewed_at=NOW() WHERE id=%s",
              (campaign_id,), commit=True)
    query_db(
        """INSERT INTO notifications (user_id, title, message, type)
           VALUES (%s,%s,%s,'success')""",
        (campaign["creator_id"], "Campaign approved!",
         f"Your campaign \"{campaign['title']}\" has been reviewed and approved. "
         f"It is now live and visible to donors."),
        commit=True,
    )
    return jsonify({"message": "Campaign approved."})


@admin_bp.route("/campaigns/<int:campaign_id>/reject", methods=["POST"])
@admin_required
def reject_campaign(campaign_id):
    campaign = query_db("SELECT * FROM campaigns WHERE id=%s", (campaign_id,), one=True)
    if not campaign:
        return jsonify({"error": "Campaign not found."}), 404
    query_db("UPDATE campaigns SET status='rejected', reviewed_at=NOW() WHERE id=%s",
              (campaign_id,), commit=True)
    query_db(
        """INSERT INTO notifications (user_id, title, message, type)
           VALUES (%s,%s,%s,'warning')""",
        (campaign["creator_id"], "Campaign rejected",
         f"Your campaign \"{campaign['title']}\" was reviewed and not approved for publication. "
         f"Contact the admin team if you'd like more detail."),
        commit=True,
    )
    return jsonify({"message": "Campaign rejected."})


@admin_bp.route("/campaigns/<int:campaign_id>/toggle-active", methods=["POST"])
@admin_required
def toggle_campaign(campaign_id):
    query_db("UPDATE campaigns SET is_active = NOT is_active WHERE id=%s", (campaign_id,), commit=True)
    return jsonify({"message": "Campaign status updated."})


# ── Stats / fraud monitoring ────────────────────────────────────────

@admin_bp.route("/stats", methods=["GET"])
@admin_required
def stats():
    row = query_db(
        """SELECT COUNT(*) AS total_donations,
           SUM(CASE WHEN is_suspicious=1 THEN 1 ELSE 0 END) AS suspicious_count,
           SUM(amount) AS total_amount, AVG(amount) AS avg_amount,
           SUM(CASE WHEN tx_hash != '' AND tx_hash IS NOT NULL THEN 1 ELSE 0 END) AS blockchain_count
           FROM donations""",
        one=True,
    )
    pending_campaigns = query_db("SELECT COUNT(*) AS cnt FROM campaigns WHERE status='pending'", one=True)
    blocked_users = query_db(
        "SELECT COUNT(*) AS cnt FROM login_blocks WHERE unblocked_early=FALSE AND blocked_until > NOW()",
        one=True,
    )
    return jsonify({
        "total_donations": row["total_donations"] or 0,
        "suspicious_count": row["suspicious_count"] or 0,
        "total_amount": float(row["total_amount"] or 0),
        "avg_amount": float(row["avg_amount"] or 0),
        "blockchain_count": row["blockchain_count"] or 0,
        "pending_campaigns": pending_campaigns["cnt"] or 0,
        "currently_blocked_users": blocked_users["cnt"] or 0,
    })


@admin_bp.route("/donations", methods=["GET"])
@admin_required
def all_donations():
    suspicious_only = request.args.get("suspicious") == "true"
    sql = """SELECT d.*, u.username AS donor_name, c.title AS campaign_title
              FROM donations d JOIN users u ON d.donor_id = u.id
              JOIN campaigns c ON d.campaign_id = c.id"""
    if suspicious_only:
        sql += " WHERE d.is_suspicious = 1"
    sql += " ORDER BY d.donated_at DESC"
    rows = query_db(sql)
    for r in rows:
        r["amount"] = float(r["amount"])
    return jsonify(rows)


# ── Users ────────────────────────────────────────────────────────────

@admin_bp.route("/users", methods=["GET"])
@admin_required
def all_users():
    rows = query_db(
        """SELECT u.id, u.username, u.email, u.is_admin, u.profile_complete, u.created_at,
           COUNT(d.id) AS donation_count,
           EXISTS(SELECT 1 FROM login_blocks lb WHERE lb.user_id=u.id
                  AND lb.unblocked_early=FALSE AND lb.blocked_until > NOW()) AS currently_blocked
           FROM users u LEFT JOIN donations d ON u.id = d.donor_id
           GROUP BY u.id ORDER BY u.created_at DESC"""
    )
    return jsonify(rows)


@admin_bp.route("/login-blocks", methods=["GET"])
@admin_required
def login_blocks():
    rows = query_db(
        """SELECT lb.*, u.username, u.email FROM login_blocks lb
           JOIN users u ON lb.user_id = u.id
           WHERE lb.unblocked_early=FALSE AND lb.blocked_until > NOW()
           ORDER BY lb.blocked_until DESC"""
    )
    return jsonify(rows)


@admin_bp.route("/login-blocks/<int:block_id>/unblock", methods=["POST"])
@admin_required
def unblock_user(block_id):
    query_db("UPDATE login_blocks SET unblocked_early=TRUE WHERE id=%s", (block_id,), commit=True)
    return jsonify({"message": "User unblocked."})


@admin_bp.route("/keystroke-logs", methods=["GET"])
@admin_required
def keystroke_logs():
    rows = query_db(
        """SELECT kl.*, u.username FROM keystroke_logs kl
           LEFT JOIN users u ON kl.user_id = u.id
           ORDER BY kl.created_at DESC LIMIT 100"""
    )
    return jsonify(rows)


@admin_bp.route("/notify/<int:user_id>", methods=["POST"])
@admin_required
def notify_user(user_id):
    data = request.get_json(force=True) or {}
    title = (data.get("title") or "Message from Admin").strip()
    message = (data.get("message") or "").strip()
    if not message:
        return jsonify({"error": "Message is required."}), 400
    query_db(
        "INSERT INTO notifications (user_id, title, message, type) VALUES (%s,%s,%s,'info')",
        (user_id, title, message), commit=True,
    )
    return jsonify({"message": "Notification sent."})


# ── Blockchain panel ─────────────────────────────────────────────────

@admin_bp.route("/blockchain", methods=["GET"])
@admin_required
def blockchain_panel():
    db_donations = query_db(
        """SELECT d.*, u.username AS donor_name, c.title AS campaign_title
           FROM donations d JOIN users u ON d.donor_id = u.id
           JOIN campaigns c ON d.campaign_id = c.id
           WHERE d.tx_hash IS NOT NULL AND d.tx_hash != ''
           ORDER BY d.donated_at DESC"""
    )
    for r in db_donations:
        r["amount"] = float(r["amount"])

    return jsonify({
        "chain_stats": blockchain.get_chain_stats(),
        "wallet_balance": blockchain.get_wallet_balance(),
        "contract_address": Config.CONTRACT_ADDRESS,
        "etherscan_base": Config.ETHERSCAN_BASE_URL,
        "db_donations": db_donations,
        "chain_donations": blockchain.get_all_donations_from_chain(),
    })
