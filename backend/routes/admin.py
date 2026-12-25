# routes/admin.py - Admin Management Panel API:
# campaign approval workflow, fraud monitoring, user/block management,
# keystroke Proof-of-Work logs, blockchain panel.

from flask import Blueprint, request, jsonify, session
from db import query_db
from utils.decorators import admin_required
from blockchain import blockchain
from ml_model import detector
from config import Config
import fraud_risk as fr
import currency as cur_helper
import payment_gateway as pg
from routes.payments import process_payment_refund

admin_bp = Blueprint("admin", __name__, url_prefix="/api/admin")


# ── Campaign approval workflow ──────────────────────────────────────

@admin_bp.route("/campaigns", methods=["GET"])
@admin_required
def all_campaigns():
    cur_helper.ensure_currency_schema()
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
        cur_helper.enrich_campaign_amounts(r)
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
    data = request.get_json(silent=True) or {}
    reason = (data.get("reason") or "").strip()
    query_db("UPDATE campaigns SET status='rejected', reviewed_at=NOW() WHERE id=%s",
              (campaign_id,), commit=True)
    msg = (
        f"Your campaign \"{campaign['title']}\" was reviewed and not approved for publication."
        + (f" Reason: {reason}" if reason else " Contact the admin team if you'd like more detail.")
    )
    query_db(
        """INSERT INTO notifications (user_id, title, message, type)
           VALUES (%s,%s,%s,'warning')""",
        (campaign["creator_id"], "Campaign rejected", msg),
        commit=True,
    )
    return jsonify({"message": "Campaign rejected."})


@admin_bp.route("/campaigns/<int:campaign_id>/toggle-active", methods=["POST"])
@admin_required
def toggle_campaign(campaign_id):
    campaign = query_db("SELECT id, is_active FROM campaigns WHERE id=%s", (campaign_id,), one=True)
    if not campaign:
        return jsonify({"error": "Campaign not found."}), 404
    new_active = not bool(campaign["is_active"])
    query_db("UPDATE campaigns SET is_active = %s WHERE id=%s", (int(new_active), campaign_id), commit=True)
    return jsonify({"message": "Campaign status updated.", "is_active": new_active})


# ── Stats / fraud monitoring ────────────────────────────────────────

@admin_bp.route("/stats", methods=["GET"])
@admin_required
def stats():
    fr.ensure_fraud_schema()
    cur_helper.ensure_currency_schema()
    pg.ensure_payment_schema()
    row = query_db(
        """SELECT COUNT(*) AS total_donations,
           SUM(CASE WHEN is_suspicious=1 THEN 1 ELSE 0 END) AS suspicious_count,
           SUM(CASE WHEN currency='USD' THEN amount * %s ELSE amount END) AS total_amount,
           AVG(CASE WHEN currency='USD' THEN amount * %s ELSE amount END) AS avg_amount,
           SUM(CASE WHEN tx_hash != '' AND tx_hash IS NOT NULL THEN 1 ELSE 0 END) AS blockchain_count
           FROM donations
           WHERE COALESCE(payment_status,'paid')='paid'""",
        (Config.USD_TO_INR_RATE, Config.USD_TO_INR_RATE),
        one=True,
    )
    pay_counts = query_db(
        """SELECT
           SUM(CASE WHEN status='pending' THEN 1 ELSE 0 END) AS pending_payments,
           SUM(CASE WHEN status='refunded' THEN 1 ELSE 0 END) AS refunded_count
           FROM payment_transactions""",
        one=True,
    ) or {}
    pending_campaigns = query_db("SELECT COUNT(*) AS cnt FROM campaigns WHERE status='pending'", one=True)
    blocked_users = query_db(
        "SELECT COUNT(DISTINCT user_id) AS cnt FROM login_blocks WHERE unblocked_early=FALSE AND blocked_until > NOW()",
        one=True,
    )
    unread_alerts = query_db(
        "SELECT COUNT(*) AS cnt FROM notifications WHERE user_id=%s AND is_read=FALSE",
        (session.get("user_id"),),
        one=True,
    )
    pending_risk_events = query_db(
        "SELECT COUNT(*) AS cnt FROM fraud_risk_events WHERE review_status='pending_review'",
        one=True,
    )
    return jsonify({
        "total_donations": row["total_donations"] or 0,
        "suspicious_count": int(row["suspicious_count"] or 0),
        "total_amount": round(float(row["total_amount"] or 0), 2),
        "avg_amount": round(float(row["avg_amount"] or 0), 2),
        "currency": Config.DEFAULT_CURRENCY,
        "blockchain_count": int(row["blockchain_count"] or 0),
        "pending_payments": int(pay_counts.get("pending_payments") or 0),
        "refunded_count": int(pay_counts.get("refunded_count") or 0),
        "pending_campaigns": pending_campaigns["cnt"] or 0,
        "currently_blocked_users": blocked_users["cnt"] or 0,
        "unread_alerts": int((unread_alerts or {}).get("cnt") or 0),
        "pending_risk_events": int((pending_risk_events or {}).get("cnt") or 0),
        "ml": detector.get_status(),
    })


@admin_bp.route("/donations", methods=["GET"])
@admin_required
def all_donations():
    fr.ensure_fraud_schema()
    cur_helper.ensure_currency_schema()
    pg.ensure_payment_schema()
    suspicious_only = request.args.get("suspicious") == "true"
    sql = """SELECT d.*, u.username AS donor_name, c.title AS campaign_title
              FROM donations d JOIN users u ON d.donor_id = u.id
              JOIN campaigns c ON d.campaign_id = c.id"""
    if suspicious_only:
        sql += " WHERE d.is_suspicious = 1"
    sql += " ORDER BY d.donated_at DESC"
    rows = query_db(sql)
    for r in rows:
        cur_helper.enrich_donation_amounts(r)
        r["payment_method"] = r.get("payment_method") or "legacy"
        r["payment_status"] = r.get("payment_status") or "paid"
        r["reason_codes"] = fr.parse_reason_codes(r.get("risk_reasons"))
        r["risk_level"] = r.get("risk_level") or detector.get_risk_level(bool(r["is_suspicious"]), r.get("anomaly_score"))
        r["review_status"] = r.get("review_status") or ("pending_review" if r["is_suspicious"] else "none")
    return jsonify(rows)


@admin_bp.route("/payments", methods=["GET"])
@admin_required
def all_payments():
    cur_helper.ensure_currency_schema()
    pg.ensure_payment_schema()
    status_filter = (request.args.get("status") or "").strip().lower()
    sql = """SELECT pt.*, u.username AS donor_name, c.title AS campaign_title
             FROM payment_transactions pt
             JOIN users u ON pt.user_id = u.id
             JOIN campaigns c ON pt.campaign_id = c.id"""
    params = []
    if status_filter in ("pending", "paid", "failed", "cancelled", "refunded"):
        sql += " WHERE pt.status=%s"
        params.append(status_filter)
    sql += " ORDER BY pt.created_at DESC, pt.id DESC LIMIT 200"
    rows = query_db(sql, tuple(params)) or []
    for r in rows:
        cur = cur_helper.normalize_currency(r.get("currency"), Config.PAYMENT_CURRENCY)
        amt = float(r.get("amount") or 0)
        r["currency"] = cur
        r["amount"] = amt
        r["amount_inr"] = cur_helper.to_inr(amt, cur)
    return jsonify(rows)


@admin_bp.route("/payments/<int:payment_id>/refund", methods=["POST"])
@admin_required
def refund_payment(payment_id):
    pg.ensure_payment_schema()
    ptx = query_db("SELECT * FROM payment_transactions WHERE id=%s", (payment_id,), one=True)
    if not ptx:
        return jsonify({"error": "Payment transaction not found."}), 404
    if ptx["status"] != "paid":
        return jsonify({"error": f"Only paid transactions can be refunded (current status: {ptx['status']})."}), 409

    data = request.get_json(silent=True) or {}
    reason = pg.sanitize_failure_reason(data.get("reason") or "Refunded by administrator")
    refund_id = None
    if ptx.get("provider_payment_id"):
        try:
            ref = pg.refund_provider_payment(
                ptx["provider_payment_id"],
                amount_paise=int(ptx["amount_paise"]),
                notes={"payment_id": str(payment_id), "reason": reason or "Admin refund"},
            )
            refund_id = ref.get("id")
        except pg.PaymentGatewayError as exc:
            return jsonify({"error": exc.message, "code": exc.code}), exc.status_code

    code, body = process_payment_refund(
        payment_tx_id=payment_id,
        refund_id=refund_id,
        refund_reason=reason,
    )
    if code == 200:
        fr.record_risk_event(
            entity_type="payment",
            entity_id=payment_id,
            user_id=ptx["user_id"],
            event_type="refund_processed",
            risk_level="Low",
            reason_codes=["ADMIN_REFUND_PROCESSED"],
            review_status="info",
        )
    return jsonify(body), code


@admin_bp.route("/donations/<int:donation_id>/review", methods=["POST"])
@admin_required
def review_donation(donation_id):
    fr.ensure_fraud_schema()
    donation = query_db(
        """SELECT d.*, c.title AS campaign_title FROM donations d
           JOIN campaigns c ON d.campaign_id = c.id WHERE d.id=%s""",
        (donation_id,), one=True,
    )
    if not donation:
        return jsonify({"error": "Donation not found."}), 404
    data = request.get_json(silent=True) or {}
    action = (data.get("action") or "clear").strip().lower()
    if action in ("approve", "false_positive"):
        action = "clear"
    elif action in ("confirm", "escalate"):
        action = "flag"
    if action not in ("clear", "flag"):
        return jsonify({"error": "Invalid review action. Use 'clear' or 'flag'."}), 400

    new_flag = action == "flag"
    new_review_status = "confirmed_suspicious" if new_flag else "cleared"
    reasons = fr.parse_reason_codes(donation.get("risk_reasons"))
    if new_flag and "ADMIN_REVIEW_FLAGGED" not in reasons and not reasons:
        reasons.append("ADMIN_REVIEW_FLAGGED")

    query_db(
        """UPDATE donations
           SET is_suspicious=%s, review_status=%s, risk_reasons=%s, reviewed_at=NOW(), reviewed_by=%s
           WHERE id=%s""",
        (int(new_flag), new_review_status, fr.serialize_reason_codes(reasons), session.get("user_id"), donation_id),
        commit=True,
    )
    event_review_status = "confirmed" if new_flag else "cleared"
    query_db(
        """UPDATE fraud_risk_events
           SET review_status=%s, reviewed_at=NOW(), reviewed_by=%s
           WHERE entity_type='donation' AND entity_id=%s AND review_status='pending_review'""",
        (event_review_status, session.get("user_id"), donation_id),
        commit=True,
    )

    if action == "clear":
        d_cur = cur_helper.normalize_currency(donation.get("currency"), Config.DEFAULT_CURRENCY)
        d_amt_inr = cur_helper.format_inr(cur_helper.to_inr(donation["amount"], d_cur))
        orig_note = f" (${float(donation['amount']):,.2f} USD)" if d_cur == "USD" else ""
        query_db(
            """INSERT INTO notifications (user_id, title, message, type)
               VALUES (%s,%s,%s,'success')""",
            (
                donation["donor_id"],
                "Donation verified by Admin",
                f"Your {d_amt_inr}{orig_note} donation to \"{donation['campaign_title']}\" "
                f"has been reviewed and marked as verified.",
            ),
            commit=True,
        )
    return jsonify({
        "message": "Donation marked as verified." if action == "clear" else "Donation confirmed for review.",
        "is_suspicious": new_flag,
        "review_status": new_review_status,
        "reason_codes": reasons,
    })


@admin_bp.route("/donations/<int:donation_id>/refund", methods=["POST"])
@admin_required
def refund_donation(donation_id):
    pg.ensure_payment_schema()
    ptx = query_db("SELECT * FROM payment_transactions WHERE donation_id=%s", (donation_id,), one=True)
    if ptx:
        return refund_payment(ptx["id"])

    don = query_db("SELECT * FROM donations WHERE id=%s", (donation_id,), one=True)
    if not don:
        return jsonify({"error": "Donation not found."}), 404
    if don.get("payment_status") == "refunded":
        return jsonify({"refunded": True, "duplicate": True, "donation_id": donation_id, "status": "refunded"}), 200

    # Legacy direct DB record without payment_transactions row
    campaign = query_db("SELECT * FROM campaigns WHERE id=%s", (don["campaign_id"],), one=True)
    don_cur = cur_helper.normalize_currency(don.get("currency"), Config.DEFAULT_CURRENCY)
    if campaign:
        camp_cur = cur_helper.normalize_currency(campaign.get("currency"), Config.DEFAULT_CURRENCY)
        deduct = cur_helper.convert_amount(don["amount"], don_cur, camp_cur)
        query_db(
            "UPDATE campaigns SET current_amount = GREATEST(0, current_amount - %s) WHERE id=%s",
            (deduct, campaign["id"]), commit=True,
        )
    query_db("UPDATE donations SET payment_status='refunded' WHERE id=%s", (donation_id,), commit=True)
    return jsonify({"refunded": True, "donation_id": donation_id, "status": "refunded"}), 200


@admin_bp.route("/risk-events", methods=["GET"])
@admin_required
def list_risk_events():
    fr.ensure_fraud_schema()
    status_filter = (request.args.get("status") or "").strip().lower()
    sql = """SELECT fre.*, u.username
             FROM fraud_risk_events fre
             LEFT JOIN users u ON fre.user_id = u.id"""
    params = []
    if status_filter in ("pending_review", "cleared", "confirmed"):
        sql += " WHERE fre.review_status=%s"
        params.append(status_filter)
    else:
        sql += " WHERE fre.event_type IN ('donation_risk','payment_dispute','repeated_payment_failures','rapid_account_change','rapid_campaign_change')"
    sql += " ORDER BY fre.created_at DESC, fre.id DESC LIMIT 100"
    rows = query_db(sql, tuple(params)) or []
    for r in rows:
        r["reason_codes"] = fr.parse_reason_codes(r.get("reason_codes"))
    return jsonify(rows)


@admin_bp.route("/risk-events/<int:event_id>/review", methods=["POST"])
@admin_required
def review_risk_event(event_id):
    fr.ensure_fraud_schema()
    evt = query_db("SELECT * FROM fraud_risk_events WHERE id=%s", (event_id,), one=True)
    if not evt:
        return jsonify({"error": "Risk event not found."}), 404
    data = request.get_json(silent=True) or {}
    action = (data.get("action") or "clear").strip().lower()
    if action in ("approve", "false_positive"):
        action = "clear"
    elif action in ("flag", "escalate"):
        action = "confirm"
    if action not in ("clear", "confirm"):
        return jsonify({"error": "Invalid review action. Use 'clear' or 'confirm'."}), 400

    new_status = "cleared" if action == "clear" else "confirmed"
    query_db(
        "UPDATE fraud_risk_events SET review_status=%s, reviewed_at=NOW(), reviewed_by=%s WHERE id=%s",
        (new_status, session.get("user_id"), event_id),
        commit=True,
    )
    if evt.get("entity_type") == "campaign" and action == "clear":
        query_db("UPDATE campaigns SET risk_flagged=FALSE WHERE id=%s", (evt["entity_id"],), commit=True)
    if evt.get("entity_type") == "donation":
        query_db(
            "UPDATE donations SET is_suspicious=%s, review_status=%s, reviewed_at=NOW(), reviewed_by=%s WHERE id=%s",
            (0 if action == "clear" else 1, "cleared" if action == "clear" else "confirmed_suspicious", session.get("user_id"), evt["entity_id"]),
            commit=True,
        )
    if action == "clear" and evt.get("user_id"):
        query_db(
            """INSERT INTO notifications (user_id, title, message, type)
               VALUES (%s,%s,%s,'success')""",
            (
                evt["user_id"],
                "Activity review cleared",
                f"Our team reviewed flagged {evt.get('event_type', 'activity').replace('_', ' ')} "
                f"on your account and cleared it as normal.",
            ),
            commit=True,
        )
    return jsonify({"message": "Risk event review updated.", "review_status": new_status})


# ── Users ────────────────────────────────────────────────────────────

@admin_bp.route("/users", methods=["GET"])
@admin_required
def all_users():
    rows = query_db(
        """SELECT u.id, u.username, u.email, u.is_admin, u.profile_complete, u.created_at,
           SUM(CASE WHEN d.id IS NOT NULL AND COALESCE(d.payment_status,'paid')='paid' THEN 1 ELSE 0 END) AS donation_count,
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
           ORDER BY lb.blocked_until DESC, lb.id DESC"""
    )
    return jsonify(rows)


@admin_bp.route("/login-blocks/<int:block_id>/unblock", methods=["POST"])
@admin_required
def unblock_user(block_id):
    block = query_db("SELECT * FROM login_blocks WHERE id=%s", (block_id,), one=True)
    if not block:
        return jsonify({"error": "Login block not found."}), 404
    query_db(
        "UPDATE login_blocks SET unblocked_early=TRUE WHERE user_id=%s AND unblocked_early=FALSE",
        (block["user_id"],), commit=True,
    )
    query_db(
        "UPDATE users SET failed_login_attempts=0 WHERE id=%s",
        (block["user_id"],), commit=True,
    )
    query_db(
        """INSERT INTO notifications (user_id, title, message, type)
           VALUES (%s,%s,%s,'info')""",
        (
            block["user_id"],
            "Login block lifted",
            "An administrator has reviewed and unblocked your account. You can now sign in again. "
            "If the earlier attempt was not you, please change your password right away.",
        ),
        commit=True,
    )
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
    user = query_db("SELECT id FROM users WHERE id=%s", (user_id,), one=True)
    if not user:
        return jsonify({"error": "User not found."}), 404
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
    cur_helper.ensure_currency_schema()
    db_donations = query_db(
        """SELECT d.*, u.username AS donor_name, c.title AS campaign_title
           FROM donations d JOIN users u ON d.donor_id = u.id
           JOIN campaigns c ON d.campaign_id = c.id
           WHERE d.tx_hash IS NOT NULL AND d.tx_hash != ''
           ORDER BY d.donated_at DESC"""
    )
    db_by_id = {}
    for r in db_donations:
        cur_helper.enrich_donation_amounts(r)
        db_by_id[r["id"]] = r

    chain_donations = blockchain.get_all_donations_from_chain()
    for cd in chain_donations:
        matched = db_by_id.get(cd.get("transactionId"))
        raw_amt = cd.get("amount", cd.get("amount_dollars", 0))
        if matched:
            cd["currency"] = matched["currency"]
            cd["amount"] = raw_amt
            cd["amount_inr"] = cur_helper.to_inr(raw_amt, matched["currency"])
        else:
            cd["currency"] = cd.get("currency") or Config.DEFAULT_CURRENCY
            cd["amount"] = raw_amt
            cd["amount_inr"] = cur_helper.to_inr(raw_amt, cd["currency"])

    return jsonify({
        "blockchain_enabled": Config.BLOCKCHAIN_ENABLED,
        "status_error": blockchain.last_error,
        "chain_stats": blockchain.get_chain_stats(),
        "wallet_balance": blockchain.get_wallet_balance(),
        "contract_address": Config.CONTRACT_ADDRESS,
        "etherscan_base": Config.ETHERSCAN_BASE_URL,
        "default_currency": Config.DEFAULT_CURRENCY,
        "payment_currency": Config.PAYMENT_CURRENCY,
        "db_donations": db_donations,
        "chain_donations": chain_donations,
    })
