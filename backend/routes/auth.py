# routes/auth.py - Registration, login (with keystroke biometrics + PoW +
# 6-hour auto-block on suspicious typing), logout, profile, password change.

from datetime import datetime, timedelta
from flask import Blueprint, request, session, jsonify
from werkzeug.security import generate_password_hash, check_password_hash

from db import query_db
from config import Config
import keystroke as ks

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")


def _log_keystroke(user_id, email_attempt, event_type, sample, distance, suspicious, pow_hash, pow_nonce):
    query_db(
        """INSERT INTO keystroke_logs
           (user_id, email_attempt, event_type, page, key_count,
            avg_dwell_ms, avg_flight_ms, distance_score, is_suspicious, pow_hash, pow_nonce)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
        (user_id, email_attempt, event_type, event_type, sample["key_count"],
         sample["avg_dwell_ms"], sample["avg_flight_ms"], distance, int(suspicious),
         pow_hash, pow_nonce),
        commit=True,
    )


def _active_block(user_id):
    return query_db(
        """SELECT * FROM login_blocks
           WHERE user_id=%s AND unblocked_early=FALSE AND blocked_until > NOW()
           ORDER BY blocked_until DESC LIMIT 1""",
        (user_id,), one=True,
    )


@auth_bp.route("/register", methods=["POST"])
def register():
    data = request.get_json(force=True) or {}
    username = (data.get("username") or "").strip()
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    events = (data.get("keystroke") or {}).get("events", [])
    pow_nonce = data.get("pow_nonce")

    if not username or not email or not password:
        return jsonify({"error": "Username, email and password are required."}), 400
    if len(password) < 6:
        return jsonify({"error": "Password must be at least 6 characters."}), 400

    existing = query_db("SELECT id FROM users WHERE username=%s OR email=%s", (username, email), one=True)
    if existing:
        return jsonify({"error": "Username or email already taken."}), 409

    sample = ks.extract_features(events)
    payload_str = ks.payload_for_pow(sample, email)
    pow_valid, pow_hash = ks.verify_pow(payload_str, pow_nonce or 0)
    if not pow_valid:
        return jsonify({"error": "Proof-of-work verification failed. Please try again."}), 400

    password_hash = generate_password_hash(password)
    user_id = query_db(
        "INSERT INTO users (username, email, password_hash) VALUES (%s,%s,%s)",
        (username, email, password_hash), commit=True,
    )

    # Store baseline keystroke profile (only if we captured a real sample)
    if sample["key_count"] >= 3:
        query_db(
            """INSERT INTO keystroke_profiles (user_id, avg_dwell_ms, avg_flight_ms, avg_total_ms, sample_count)
               VALUES (%s,%s,%s,%s,1)""",
            (user_id, sample["avg_dwell_ms"], sample["avg_flight_ms"], sample["avg_total_ms"]),
            commit=True,
        )

    _log_keystroke(user_id, email, "register", sample, None, False, pow_hash, pow_nonce or 0)

    return jsonify({"message": "Account created successfully. Please log in."}), 201


@auth_bp.route("/login", methods=["POST"])
def login():
    data = request.get_json(force=True) or {}
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    events = (data.get("keystroke") or {}).get("events", [])
    pow_nonce = data.get("pow_nonce")

    user = query_db("SELECT * FROM users WHERE email=%s", (email,), one=True)

    sample = ks.extract_features(events)
    payload_str = ks.payload_for_pow(sample, email)
    pow_valid, pow_hash = ks.verify_pow(payload_str, pow_nonce or 0)
    if not pow_valid:
        return jsonify({"error": "Proof-of-work verification failed. Please try again."}), 400

    if not user or not check_password_hash(user["password_hash"], password):
        _log_keystroke(user["id"] if user else None, email, "login", sample, None, False, pow_hash, pow_nonce or 0)
        return jsonify({"error": "Invalid email or password."}), 401

    # Already blocked from an earlier suspicious attempt?
    block = _active_block(user["id"])
    if block:
        return jsonify({
            "error": "This account is temporarily blocked due to suspicious login activity.",
            "blocked_until": block["blocked_until"].isoformat(),
        }), 403

    profile = query_db("SELECT * FROM keystroke_profiles WHERE user_id=%s", (user["id"],), one=True)

    distance = None
    suspicious = False
    if profile and sample["key_count"] >= 3:
        distance = ks.compare_to_profile(sample, profile)
        suspicious = ks.is_suspicious(distance)

    _log_keystroke(user["id"], email, "login", sample, distance, suspicious, pow_hash, pow_nonce or 0)

    if suspicious:
        blocked_until = datetime.now() + timedelta(hours=Config.LOGIN_BLOCK_HOURS)
        query_db(
            "INSERT INTO login_blocks (user_id, reason, blocked_until) VALUES (%s,%s,%s)",
            (user["id"], f"Keystroke pattern distance {distance} exceeded threshold", blocked_until),
            commit=True,
        )
        query_db(
            """INSERT INTO notifications (user_id, title, message, type)
               VALUES (%s,%s,%s,'danger')""",
            (user["id"], "URGENT: Please change your password",
             "We detected suspicious keystroke activity during a login attempt on your account. "
             "Someone may be trying to access your account. Please update your password as soon as "
             f"possible from your profile page. Your account has been temporarily blocked from logging "
             f"in for {Config.LOGIN_BLOCK_HOURS} hours. If this was not you, consider it a serious warning."),
            commit=True,
        )
        return jsonify({
            "error": f"Suspicious login activity detected. Account blocked for {Config.LOGIN_BLOCK_HOURS} hours.",
            "blocked_until": blocked_until.isoformat(),
        }), 403

    # Legit login -> refine the baseline profile with a rolling average
    if profile and sample["key_count"] >= 3:
        n = profile["sample_count"]
        new_dwell = (profile["avg_dwell_ms"] * n + sample["avg_dwell_ms"]) / (n + 1)
        new_flight = (profile["avg_flight_ms"] * n + sample["avg_flight_ms"]) / (n + 1)
        new_total = (profile["avg_total_ms"] * n + sample["avg_total_ms"]) / (n + 1)
        query_db(
            """UPDATE keystroke_profiles
               SET avg_dwell_ms=%s, avg_flight_ms=%s, avg_total_ms=%s, sample_count=sample_count+1
               WHERE user_id=%s""",
            (new_dwell, new_flight, new_total, user["id"]), commit=True,
        )
    elif not profile and sample["key_count"] >= 3:
        query_db(
            """INSERT INTO keystroke_profiles (user_id, avg_dwell_ms, avg_flight_ms, avg_total_ms, sample_count)
               VALUES (%s,%s,%s,%s,1)""",
            (user["id"], sample["avg_dwell_ms"], sample["avg_flight_ms"], sample["avg_total_ms"]),
            commit=True,
        )

    session["user_id"] = user["id"]
    session["username"] = user["username"]
    session["is_admin"] = bool(user["is_admin"])

    return jsonify({
        "message": f"Welcome back, {user['username']}!",
        "user": {
            "id": user["id"], "username": user["username"], "email": user["email"],
            "is_admin": bool(user["is_admin"]), "profile_complete": bool(user["profile_complete"]),
        },
    })


@auth_bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return jsonify({"message": "Logged out."})


@auth_bp.route("/me", methods=["GET"])
def me():
    if "user_id" not in session:
        return jsonify({"user": None}), 200
    user = query_db("SELECT * FROM users WHERE id=%s", (session["user_id"],), one=True)
    if not user:
        session.clear()
        return jsonify({"user": None}), 200
    return jsonify({"user": {
        "id": user["id"], "username": user["username"], "email": user["email"],
        "is_admin": bool(user["is_admin"]), "profile_complete": bool(user["profile_complete"]),
        "full_name": user["full_name"], "phone": user["phone"],
        "street_address": user["street_address"], "city": user["city"],
        "country": user["country"], "bio": user["bio"],
    }})


@auth_bp.route("/profile", methods=["PUT"])
def update_profile():
    if "user_id" not in session:
        return jsonify({"error": "Authentication required."}), 401
    data = request.get_json(force=True) or {}
    fields = ["full_name", "phone", "street_address", "city", "country", "bio"]
    values = [(data.get(f) or "").strip() for f in fields]

    profile_complete = all([values[0], values[1], values[2], values[3], values[4]])

    query_db(
        """UPDATE users SET full_name=%s, phone=%s, street_address=%s, city=%s,
           country=%s, bio=%s, profile_complete=%s WHERE id=%s""",
        (*values, profile_complete, session["user_id"]), commit=True,
    )
    return jsonify({"message": "Profile updated.", "profile_complete": profile_complete})


@auth_bp.route("/password", methods=["PUT"])
def change_password():
    if "user_id" not in session:
        return jsonify({"error": "Authentication required."}), 401
    data = request.get_json(force=True) or {}
    current = data.get("current_password") or ""
    new = data.get("new_password") or ""

    user = query_db("SELECT * FROM users WHERE id=%s", (session["user_id"],), one=True)
    if not check_password_hash(user["password_hash"], current):
        return jsonify({"error": "Current password is incorrect."}), 400
    if len(new) < 6:
        return jsonify({"error": "New password must be at least 6 characters."}), 400

    query_db("UPDATE users SET password_hash=%s WHERE id=%s",
              (generate_password_hash(new), session["user_id"]), commit=True)
    return jsonify({"message": "Password updated successfully."})
