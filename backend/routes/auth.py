# routes/auth.py - Registration, login (with keystroke biometrics + PoW +
# 6-hour auto-block on suspicious typing or 3 failed passwords), logout, profile, password.

from datetime import datetime, timedelta
import re
from flask import Blueprint, request, session, jsonify, current_app
from werkzeug.security import generate_password_hash, check_password_hash

from db import get_db, query_db
from config import Config
import keystroke as ks
import fraud_risk as fr
from utils.decorators import validate_flask_live_session
from utils.rate_limit import SlidingWindowLimiter

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")
_SCHEMA_VERIFIED = False
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_LOGIN_LIMITER = SlidingWindowLimiter(max_requests=25, window_seconds=60)
_REGISTER_LIMITER = SlidingWindowLimiter(max_requests=15, window_seconds=60)
_PASSWORD_CHANGE_LIMITER = SlidingWindowLimiter(max_requests=5, window_seconds=300)


def _client_ip() -> str:
    if Config.TRUST_PROXY_HEADERS:
        forwarded = (request.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
        if forwarded:
            return forwarded
    return request.remote_addr or "local"


def _rate_limits_enabled() -> bool:
    return (not current_app.config.get("TESTING")) or bool(current_app.config.get("ENFORCE_SECURITY_GUARDS"))


def _ensure_keystroke_schema():
    """Idempotently add extended biometric and session revocation columns on live MySQL if missing."""
    global _SCHEMA_VERIFIED
    if _SCHEMA_VERIFIED or current_app.config.get("TESTING"):
        return
    conn = None
    try:
        conn = get_db()
        with conn.cursor() as cur:
            cur.execute("SHOW COLUMNS FROM users LIKE 'failed_login_attempts'")
            if not cur.fetchone():
                cur.execute("ALTER TABLE users ADD COLUMN failed_login_attempts INT NOT NULL DEFAULT 0 AFTER profile_complete")

            cur.execute("SHOW COLUMNS FROM users LIKE 'token_version'")
            if not cur.fetchone():
                cur.execute("ALTER TABLE users ADD COLUMN token_version INT NOT NULL DEFAULT 1 AFTER failed_login_attempts")

            cur.execute("SHOW COLUMNS FROM keystroke_profiles LIKE 'protected_profile'")
            if not cur.fetchone():
                cur.execute("ALTER TABLE keystroke_profiles ADD COLUMN protected_profile TEXT NULL AFTER avg_total_ms")

            needed_log_cols = {
                "pause_count": "INT NOT NULL DEFAULT 0 AFTER avg_flight_ms",
                "backspace_count": "INT NOT NULL DEFAULT 0 AFTER pause_count",
                "long_press_count": "INT NOT NULL DEFAULT 0 AFTER backspace_count",
                "match_status": "VARCHAR(20) NOT NULL DEFAULT 'enrolled' AFTER distance_score",
            }
            for col, ddl in needed_log_cols.items():
                cur.execute("SHOW COLUMNS FROM keystroke_logs LIKE %s", (col,))
                if not cur.fetchone():
                    cur.execute(f"ALTER TABLE keystroke_logs ADD COLUMN {col} {ddl}")
        conn.commit()
        _SCHEMA_VERIFIED = True
    except Exception:
        if conn:
            conn.rollback()
    finally:
        if conn:
            conn.close()


def _log_keystroke(user_id, email_attempt, event_type, sample, distance, suspicious, pow_hash, pow_nonce, match_status="enrolled"):
    masked_email = ks.mask_email(email_attempt)
    query_db(
        """INSERT INTO keystroke_logs
           (user_id, email_attempt, event_type, page, key_count,
            avg_dwell_ms, avg_flight_ms, pause_count, backspace_count, long_press_count,
            distance_score, match_status, is_suspicious, pow_hash, pow_nonce)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
        (
            user_id,
            masked_email,
            event_type,
            event_type,
            sample["key_count"],
            sample["avg_dwell_ms"],
            sample["avg_flight_ms"],
            sample.get("pause_count", 0),
            sample.get("backspace_count", 0),
            sample.get("long_press_count", 0),
            distance,
            match_status,
            int(suspicious),
            pow_hash,
            pow_nonce,
        ),
        commit=True,
    )


def _parse_block_datetime(raw_dt):
    if isinstance(raw_dt, datetime):
        return raw_dt.replace(tzinfo=None) if raw_dt.tzinfo else raw_dt
    if isinstance(raw_dt, str) and raw_dt.strip():
        try:
            parsed = datetime.fromisoformat(raw_dt.strip())
            return parsed.replace(tzinfo=None) if parsed.tzinfo else parsed
        except ValueError:
            return None
    return None


def _format_blocked_until(dt):
    parsed = _parse_block_datetime(dt)
    if parsed is None:
        return None
    return parsed.astimezone().isoformat()


def _resolve_active_block(user):
    """Return active 6-hour block, or automatically expire stale blocks and reset counter."""
    now = datetime.now()
    block = query_db(
        """SELECT * FROM login_blocks
           WHERE user_id=%s AND unblocked_early=FALSE
           ORDER BY blocked_until DESC, id DESC LIMIT 1""",
        (user["id"],), one=True,
    )
    if not block or block.get("unblocked_early"):
        return None

    blocked_until = _parse_block_datetime(block.get("blocked_until"))
    if blocked_until is not None and blocked_until > now:
        return block

    # Block window has expired: clear expired block and reset failed-attempt counter.
    query_db(
        "UPDATE login_blocks SET unblocked_early=TRUE WHERE user_id=%s AND unblocked_early=FALSE",
        (user["id"],), commit=True,
    )
    if int(user.get("failed_login_attempts") or 0) > 0:
        query_db(
            "UPDATE users SET failed_login_attempts=0 WHERE id=%s",
            (user["id"],), commit=True,
        )
        user["failed_login_attempts"] = 0
    return None


def _parse_pow_nonce(raw_nonce):
    if raw_nonce is None:
        return 0
    try:
        nonce = int(raw_nonce)
        return nonce if nonce >= 0 else None
    except (TypeError, ValueError):
        return None


def _save_protected_profile(user_id, profile):
    protected_blob = ks.protect_profile(profile)
    sample_count = max(int(profile.get("sample_count") or 1), 1)
    existing = query_db("SELECT id FROM keystroke_profiles WHERE user_id=%s", (user_id,), one=True)
    if existing:
        query_db(
            """UPDATE keystroke_profiles
               SET avg_dwell_ms=0, avg_flight_ms=0, avg_total_ms=0,
                   protected_profile=%s, sample_count=%s
               WHERE user_id=%s""",
            (protected_blob, sample_count, user_id),
            commit=True,
        )
    else:
        query_db(
            """INSERT INTO keystroke_profiles
               (user_id, avg_dwell_ms, avg_flight_ms, avg_total_ms, protected_profile, sample_count)
               VALUES (%s,0,0,0,%s,%s)""",
            (user_id, protected_blob, sample_count),
            commit=True,
        )


def _blocked_login_response(blocked_until):
    session.clear()
    parsed = _parse_block_datetime(blocked_until)
    remaining_seconds = int(max(0, (parsed - datetime.now()).total_seconds())) if parsed else 0
    return jsonify({
        "error": "Your account is blocked. Please try again later.",
        "is_blocked": True,
        "blocked_until": _format_blocked_until(blocked_until),
        "remaining_seconds": remaining_seconds,
    }), 403


def _create_login_block(user, reason, user_title, user_msg, admin_title, admin_msg):
    blocked_until = datetime.now() + timedelta(hours=Config.LOGIN_BLOCK_HOURS)
    query_db(
        "INSERT INTO login_blocks (user_id, reason, blocked_until) VALUES (%s,%s,%s)",
        (user["id"], reason, blocked_until),
        commit=True,
    )
    query_db(
        """INSERT INTO notifications (user_id, title, message, type)
           VALUES (%s,%s,%s,'danger')""",
        (user["id"], user_title, user_msg),
        commit=True,
    )
    admins = query_db("SELECT id FROM users WHERE is_admin=TRUE") or []
    for adm in admins:
        if adm["id"] == user["id"]:
            continue
        query_db(
            """INSERT INTO notifications (user_id, title, message, type)
               VALUES (%s,%s,%s,'warning')""",
            (adm["id"], admin_title, admin_msg),
            commit=True,
        )
    return blocked_until


def _complete_login_response(user, biometric_status, fallback_reason=None, extra=None):
    if int(user.get("failed_login_attempts") or 0) > 0:
        query_db("UPDATE users SET failed_login_attempts=0 WHERE id=%s", (user["id"],), commit=True)

    # Clear prior cookie keys first to prevent session fixation attacks.
    session.clear()
    session.permanent = True
    session["user_id"] = user["id"]
    session["username"] = user["username"]
    session["is_admin"] = bool(user["is_admin"])
    session["token_version"] = int(user.get("token_version") or 1)

    body = {
        "authenticated": True,
        "message": f"Welcome back, {user['username']}!",
        "biometric_status": biometric_status,
        "user": {
            "id": user["id"], "username": user["username"], "email": user["email"],
            "is_admin": bool(user["is_admin"]), "profile_complete": bool(user["profile_complete"]),
        },
    }
    if fallback_reason:
        body["fallback_reason"] = fallback_reason
    if extra:
        body.update(extra)
    return jsonify(body), 200


@auth_bp.route("/config", methods=["GET"])
def auth_config():
    return jsonify({
        "pow_difficulty": Config.POW_DIFFICULTY,
        "uncertainty_threshold": Config.KEYSTROKE_UNCERTAINTY_THRESHOLD,
        "suspicion_threshold": Config.KEYSTROKE_SUSPICION_THRESHOLD,
        "max_failed_login_attempts": Config.MAX_FAILED_LOGIN_ATTEMPTS,
        "login_block_hours": Config.LOGIN_BLOCK_HOURS,
    })


@auth_bp.route("/register", methods=["POST"])
def register():
    _ensure_keystroke_schema()
    if _rate_limits_enabled():
        allowed, retry_after = _REGISTER_LIMITER.allow(_client_ip())
        if not allowed:
            return jsonify({"error": f"Too many registration attempts. Please try again in {retry_after}s."}), 429

    data = request.get_json(force=True) or {}
    username = (data.get("username") or "").strip()
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    sample = ks.features_from_payload(data.get("keystroke"))
    pow_nonce = _parse_pow_nonce(data.get("pow_nonce"))

    if pow_nonce is None:
        return jsonify({"error": "Invalid proof-of-work nonce."}), 400
    if not username or not email or not password:
        return jsonify({"error": "Username, email and password are required."}), 400
    if len(username) < 3 or len(username) > 50:
        return jsonify({"error": "Username must be between 3 and 50 characters."}), 400
    if len(email) > 120 or not _EMAIL_RE.match(email):
        return jsonify({"error": "Please provide a valid email address."}), 400
    if len(password) < 6 or len(password) > 128:
        return jsonify({"error": "Password must be between 6 and 128 characters."}), 400

    existing = query_db("SELECT id FROM users WHERE username=%s OR email=%s", (username, email), one=True)
    if existing:
        return jsonify({"error": "Username or email already taken."}), 409

    payload_str = ks.payload_for_pow(sample, email)
    pow_valid, pow_hash = ks.verify_pow(payload_str, pow_nonce)
    if not pow_valid:
        return jsonify({"error": "Proof-of-work verification failed. Please try again."}), 400

    password_hash = generate_password_hash(password)
    try:
        user_id = query_db(
            "INSERT INTO users (username, email, password_hash) VALUES (%s,%s,%s)",
            (username, email, password_hash), commit=True,
        )
    except Exception as exc:
        if "duplicate" in str(exc).lower() or "1062" in str(exc) or "unique" in str(exc).lower():
            return jsonify({"error": "Username or email already taken."}), 409
        raise

    # Store protected baseline profile only from clean typing samples (no long-press outliers)
    enrolled = (
        sample["key_count"] >= 3
        and sample["long_press_count"] == 0
        and sample["backspace_count"] <= 1
    )
    if enrolled:
        profile = ks.build_profile_from_sample(sample)
        _save_protected_profile(user_id, profile)
        match_status = "enrolled"
    else:
        match_status = "fallback"

    _log_keystroke(user_id, email, "register", sample, None, False, pow_hash, pow_nonce, match_status=match_status)

    return jsonify({
        "message": "Account created successfully. Please log in.",
        "biometric_enrolled": enrolled,
    }), 201


@auth_bp.route("/login", methods=["POST"])
def login():
    _ensure_keystroke_schema()
    if _rate_limits_enabled():
        allowed, retry_after = _LOGIN_LIMITER.allow(_client_ip())
        if not allowed:
            return jsonify({"error": f"Too many sign-in attempts. Please wait {retry_after}s and try again."}), 429

    data = request.get_json(force=True) or {}
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    if not email or not password:
        return jsonify({"error": "Email and password are required."}), 400
    sample = ks.features_from_payload(data.get("keystroke"))
    pow_nonce = _parse_pow_nonce(data.get("pow_nonce"))
    use_fallback = bool(data.get("use_fallback"))
    fallback_token = data.get("fallback_token")

    if pow_nonce is None:
        return jsonify({"error": "Invalid proof-of-work nonce."}), 400

    payload_str = ks.payload_for_pow(sample, email)
    pow_valid, pow_hash = ks.verify_pow(payload_str, pow_nonce)
    if not pow_valid:
        return jsonify({"error": "Proof-of-work verification failed. Please try again."}), 400

    user = query_db("SELECT * FROM users WHERE email=%s", (email,), one=True)

    # Reject any login attempt for an active block before password/biometric checks without extending it.
    if user:
        block = _resolve_active_block(user)
        if block:
            return _blocked_login_response(block["blocked_until"])

    # Password authentication always runs before biometrics; biometrics supplement, never replace, passwords.
    if not user or not check_password_hash(user["password_hash"], password):
        session.clear()
        _log_keystroke(
            user["id"] if user else None, email, "login", sample,
            None, False, pow_hash, pow_nonce, match_status="auth_failed",
        )
        if not user:
            return jsonify({"error": "Invalid email or password."}), 401

        attempts = int(user.get("failed_login_attempts") or 0) + 1
        max_attempts = max(int(Config.MAX_FAILED_LOGIN_ATTEMPTS), 1)
        query_db(
            "UPDATE users SET failed_login_attempts=%s WHERE id=%s",
            (attempts, user["id"]),
            commit=True,
        )
        if attempts >= max_attempts:
            masked = ks.mask_email(email)
            blocked_until = _create_login_block(
                user,
                reason=f"Exceeded {max_attempts} consecutive incorrect password attempts",
                user_title="URGENT: Account temporarily blocked",
                user_msg=(
                    f"Your account was temporarily blocked for {Config.LOGIN_BLOCK_HOURS} hours after "
                    f"{max_attempts} incorrect password attempts. If this was not you, update your password."
                ),
                admin_title="Security Alert: Account blocked (failed passwords)",
                admin_msg=(
                    f"Account {user['username']} ({masked}) was automatically blocked for "
                    f"{Config.LOGIN_BLOCK_HOURS} hours after {max_attempts} incorrect password attempts."
                ),
            )
            return _blocked_login_response(blocked_until)

        remaining = max_attempts - attempts
        word = "attempt" if remaining == 1 else "attempts"
        return jsonify({
            "error": f"Invalid email or password. {remaining} {word} remaining.",
            "remaining_attempts": remaining,
        }), 401

    # Explicit fallback path after an uncertain biometric challenge
    if use_fallback and fallback_token is not None:
        if not ks.verify_fallback_token(fallback_token, user["id"], email):
            return jsonify({"error": "Fallback verification expired or invalid. Please sign in again."}), 401
        _log_keystroke(user["id"], email, "login", sample, None, False, pow_hash, pow_nonce, match_status="fallback")
        return _complete_login_response(user, "fallback", fallback_reason="user_confirmed_fallback")

    profile_row = query_db("SELECT * FROM keystroke_profiles WHERE user_id=%s", (user["id"],), one=True)
    profile = ks.unprotect_profile(profile_row)

    eval_res = ks.evaluate_keystroke(sample, profile)
    status = eval_res["status"]
    distance = eval_res["distance"]
    suspicious = eval_res["is_suspicious"]

    _log_keystroke(
        user["id"], email, "login", sample, distance, suspicious,
        pow_hash, pow_nonce, match_status=status,
    )

    if status == "suspicious":
        masked = ks.mask_email(email)
        blocked_until = _create_login_block(
            user,
            reason=f"Keystroke pattern distance {distance} exceeded threshold",
            user_title="URGENT: Please change your password",
            user_msg=(
                "We detected suspicious keystroke activity during a login attempt on your account. "
                "Someone may be trying to access your account. Your account has been temporarily blocked "
                f"from logging in for {Config.LOGIN_BLOCK_HOURS} hours. Please change your password as soon "
                "as possible."
            ),
            admin_title="Security Alert: Suspicious login blocked",
            admin_msg=(
                f"Account {user['username']} ({masked}) was automatically blocked for "
                f"{Config.LOGIN_BLOCK_HOURS} hours due to suspicious keystroke behavior."
            ),
        )
        return _blocked_login_response(blocked_until)

    if status == "uncertain":
        token = ks.create_fallback_token(user["id"], email)
        return jsonify({
            "authenticated": False,
            "biometric_status": "uncertain",
            "message": "Your typing pattern differed slightly from your enrolled profile. Please retype your password to verify, or continue with password fallback.",
            "reasons": eval_res["reasons"],
            "long_press_detected": eval_res["long_press_detected"],
            "typo_detected": eval_res["typo_detected"],
            "can_retry": True,
            "can_fallback": True,
            "fallback_token": token,
        }), 202

    if status == "fallback":
        if profile is None and eval_res["should_update_profile"]:
            _save_protected_profile(user["id"], ks.build_profile_from_sample(sample))
        return _complete_login_response(
            user,
            "fallback",
            fallback_reason=eval_res["fallback_reason"],
            extra={"long_press_detected": eval_res["long_press_detected"]},
        )

    # status == "match" -> refine baseline only on clean typing (no typos, no long press)
    if eval_res["should_update_profile"]:
        updated_profile = ks.update_profile_rolling(profile, sample)
        _save_protected_profile(user["id"], updated_profile)

    return _complete_login_response(
        user,
        "match",
        extra={"typo_detected": eval_res["typo_detected"]},
    )


@auth_bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return jsonify({"message": "Logged out."})


@auth_bp.route("/me", methods=["GET"])
def me():
    if "user_id" not in session:
        return jsonify({"user": None}), 200
    if current_app.config.get("ENFORCE_LIVE_SESSION_CHECK") or not current_app.config.get("TESTING"):
        user, err = validate_flask_live_session()
        if err or not user:
            session.clear()
            return jsonify({"user": None}), 200
    else:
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
    fr.ensure_fraud_schema()
    live_user, err = validate_flask_live_session()
    if err or not live_user:
        return err
    data = request.get_json(force=True) or {}
    fields = ["full_name", "phone", "street_address", "city", "country", "bio"]
    values = [(data.get(f) or "").strip() for f in fields]

    profile_complete = all([values[0], values[1], values[2], values[3], values[4]])

    query_db(
        """UPDATE users SET full_name=%s, phone=%s, street_address=%s, city=%s,
           country=%s, bio=%s, profile_complete=%s WHERE id=%s""",
        (*values, profile_complete, session["user_id"]), commit=True,
    )
    fr.record_account_change_signal(session["user_id"], "PROFILE_UPDATED")
    return jsonify({"message": "Profile updated.", "profile_complete": profile_complete})


@auth_bp.route("/password", methods=["PUT"])
def change_password():
    _ensure_keystroke_schema()
    fr.ensure_fraud_schema()
    live_user, err = validate_flask_live_session()
    if err or not live_user:
        return err

    data = request.get_json(force=True) or {}
    current = data.get("current_password") or ""
    new = data.get("new_password") or ""
    sample = ks.features_from_payload(data.get("keystroke"))

    user = query_db("SELECT * FROM users WHERE id=%s", (session["user_id"],), one=True)
    if not user or not check_password_hash(user["password_hash"], current):
        if _rate_limits_enabled():
            allowed, retry_after = _PASSWORD_CHANGE_LIMITER.allow(f"pw:{session.get('user_id')}:{_client_ip()}")
            if not allowed:
                return jsonify({"error": f"Too many incorrect password attempts. Try again in {retry_after}s."}), 429
        return jsonify({"error": "Current password is incorrect."}), 400
    if len(new) < 6 or len(new) > 128:
        return jsonify({"error": "New password must be between 6 and 128 characters."}), 400
    if check_password_hash(user["password_hash"], new):
        return jsonify({"error": "New password must be different from your current password."}), 400

    next_ver = int(user.get("token_version") or 1) + 1
    query_db(
        "UPDATE users SET password_hash=%s, token_version=COALESCE(token_version, 1) + 1 WHERE id=%s",
        (generate_password_hash(new), session["user_id"]),
        commit=True,
    )
    session["token_version"] = next_ver

    # Refresh or reset keystroke baseline because a new password has a different length and rhythm
    if sample["key_count"] >= 3 and sample["long_press_count"] == 0 and sample["backspace_count"] <= 1:
        _save_protected_profile(session["user_id"], ks.build_profile_from_sample(sample))
    else:
        query_db("DELETE FROM keystroke_profiles WHERE user_id=%s", (session["user_id"],), commit=True)

    fr.record_account_change_signal(session["user_id"], "PASSWORD_UPDATED")
    return jsonify({"message": "Password updated successfully."})
