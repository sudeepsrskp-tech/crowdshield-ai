# utils/decorators.py - Session-based auth guards for JSON API routes.

from functools import wraps
from flask import session, jsonify


def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "user_id" not in session:
            return jsonify({"error": "Authentication required. Please log in."}), 401
        return f(*args, **kwargs)
    return decorated


def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "user_id" not in session:
            return jsonify({"error": "Authentication required. Please log in."}), 401
        if not session.get("is_admin"):
            return jsonify({"error": "Admin access required."}), 403
        return f(*args, **kwargs)
    return decorated
