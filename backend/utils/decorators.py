"""Session-based auth guards with live DB user, token_version, block, and RBAC checks."""

from datetime import datetime
from functools import wraps

from flask import current_app, jsonify, session

from db import query_db


def _parse_dt(raw_dt):
    if isinstance(raw_dt, datetime):
        return raw_dt.replace(tzinfo=None) if raw_dt.tzinfo else raw_dt
    if isinstance(raw_dt, str) and raw_dt.strip():
        try:
            parsed = datetime.fromisoformat(raw_dt.strip())
            return parsed.replace(tzinfo=None) if parsed.tzinfo else parsed
        except ValueError:
            return None
    return None


def validate_flask_live_session():
    """Verify session user against live DB user, token_version, and active login_blocks.

    Returns (user_dict_or_None, error_tuple_or_None).
    Skips extra DB roundtrips only when Flask is running under mocked-DB unit tests
    unless app.config['ENFORCE_LIVE_SESSION_CHECK'] is enabled explicitly.
    """
    user_id = session.get("user_id")
    if not user_id:
        return None, (jsonify({"error": "Authentication required. Please log in."}), 401)

    if current_app.config.get("TESTING") and not current_app.config.get("ENFORCE_LIVE_SESSION_CHECK"):
        return {
            "id": user_id,
            "username": session.get("username", ""),
            "is_admin": bool(session.get("is_admin", False)),
            "token_version": session.get("token_version", 1),
        }, None

    user = query_db("SELECT * FROM users WHERE id=%s", (user_id,), one=True)
    if not user:
        session.clear()
        return None, (jsonify({"error": "User account no longer exists. Please log in again."}), 401)

    if "token_version" in session:
        if int(user.get("token_version") or 1) != int(session["token_version"] or 1):
            session.clear()
            return None, (jsonify({"error": "Session has been revoked. Please log in again."}), 401)

    block = query_db(
        """SELECT id, blocked_until, unblocked_early FROM login_blocks
           WHERE user_id=%s AND unblocked_early=FALSE
           ORDER BY blocked_until DESC, id DESC LIMIT 1""",
        (user_id,),
        one=True,
    )
    if block and not block.get("unblocked_early"):
        blocked_until = _parse_dt(block.get("blocked_until"))
        if blocked_until is not None and blocked_until > datetime.now():
            session.clear()
            remaining_seconds = int(max(0, (blocked_until - datetime.now()).total_seconds()))
            return None, (
                jsonify({
                    "error": "Your account is blocked. Please try again later.",
                    "is_blocked": True,
                    "remaining_seconds": remaining_seconds,
                }),
                403,
            )

    return user, None


def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        _user, err = validate_flask_live_session()
        if err:
            return err
        return f(*args, **kwargs)
    return decorated


def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        user, err = validate_flask_live_session()
        if err:
            return err
        if not bool(user.get("is_admin")):
            return jsonify({"error": "Admin access required."}), 403
        return f(*args, **kwargs)
    return decorated
