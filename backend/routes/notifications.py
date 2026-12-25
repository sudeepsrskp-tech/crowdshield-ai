# routes/notifications.py - "Messages from Admin" feed shown on user dashboard.

from flask import Blueprint, session, jsonify
from db import query_db
from utils.decorators import login_required

notifications_bp = Blueprint("notifications", __name__, url_prefix="/api/notifications")


@notifications_bp.route("", methods=["GET"])
@login_required
def list_notifications():
    rows = query_db(
        "SELECT * FROM notifications WHERE user_id=%s ORDER BY created_at DESC LIMIT 30",
        (session["user_id"],),
    )
    return jsonify(rows)


@notifications_bp.route("/<int:notif_id>/read", methods=["POST"])
@login_required
def mark_read(notif_id):
    query_db(
        "UPDATE notifications SET is_read=TRUE WHERE id=%s AND user_id=%s",
        (notif_id, session["user_id"]), commit=True,
    )
    return jsonify({"message": "Marked as read."})


@notifications_bp.route("/read-all", methods=["POST"])
@login_required
def mark_all_read():
    query_db(
        "UPDATE notifications SET is_read=TRUE WHERE user_id=%s AND is_read=FALSE",
        (session["user_id"],), commit=True,
    )
    return jsonify({"message": "All notifications marked as read."})
