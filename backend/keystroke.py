# keystroke.py - Biometric Keystroke Authentication + Proof-of-Work
#
# The frontend captures raw key timing while the user types their password
# (keydown/keyup timestamps, in milliseconds) and sends it as a small array:
#   events = [{"key": "k", "type": "down", "t": 12.4}, {"key": "k", "type": "up", "t": 88.1}, ...]
#
# From that we compute:
#   - dwell time  = how long each key is held down (keyup - keydown for same key)
#   - flight time = gap between releasing one key and pressing the next
#
# On register, we store the user's baseline profile (their "typing fingerprint").
# On every login, we compare the new sample against that baseline using a
# normalized distance. If it's too far off, the login is flagged suspicious
# and the account is auto-blocked for LOGIN_BLOCK_HOURS.
#
# Proof-of-Work: before the server accepts a keystroke sample, the client must
# find a nonce such that sha256(sample_json + nonce) starts with N hex zeros.
# This is a lightweight anti-bot/anti-spam measure (same idea as Bitcoin mining,
# just for gatekeeping login attempts instead of blocks) - it makes scripted
# credential-stuffing attacks computationally expensive.

import base64
import hashlib
import json
import math
from cryptography.fernet import Fernet, InvalidToken
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
from config import Config

_IGNORED_KEYS = {
    "", "Unidentified",
    "Shift", "ShiftLeft", "ShiftRight",
    "Control", "ControlLeft", "ControlRight",
    "Alt", "AltLeft", "AltRight",
    "Meta", "MetaLeft", "MetaRight",
    "CapsLock", "Tab", "Enter", "Escape",
    "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight",
}
_CORRECTION_KEYS = {"Backspace", "Delete"}
_LONG_PRESS_THRESHOLD_MS = 450.0
_DWELL_CAP_FOR_SINGLE_OUTLIER_MS = 600.0
_DWELL_CAP_FOR_SUSTAINED_MS = 2500.0
_MAX_DWELL_MS = 10000.0
_MAX_FLIGHT_MS = 2000.0
_PAUSE_THRESHOLD_MS = 500.0
_MAX_PAUSE_MS = 5000.0
_MAX_GAP_MS = 1500.0
_FALLBACK_SALT = "keystroke-fallback-v1"


def empty_features() -> dict:
    return {
        "key_count": 0,
        "avg_dwell_ms": 0.0,
        "avg_flight_ms": 0.0,
        "avg_total_ms": 0.0,
        "pace_ms_per_key": 0.0,
        "pause_count": 0,
        "avg_pause_ms": 0.0,
        "backspace_count": 0,
        "long_press_count": 0,
        "max_dwell_ms": 0.0,
    }


def _to_float(val, default=0.0, lo=0.0, hi=60000.0) -> float:
    try:
        if isinstance(val, bool):
            return default
        num = float(val)
        if not math.isfinite(num):
            return default
        return round(max(lo, min(hi, num)), 2)
    except (TypeError, ValueError):
        return default


def _to_int(val, default=0, lo=0, hi=500) -> int:
    try:
        if isinstance(val, bool):
            return default
        num = int(val)
        return max(lo, min(hi, num))
    except (TypeError, ValueError):
        return default


def normalize_features(raw: dict) -> dict:
    """Sanitize and bound pre-computed aggregate timing features (never retains raw keys)."""
    if not isinstance(raw, dict):
        return empty_features()
    return {
        "key_count": _to_int(raw.get("key_count"), 0, 0, 256),
        "avg_dwell_ms": _to_float(raw.get("avg_dwell_ms"), 0.0, 0.0, _MAX_DWELL_MS),
        "avg_flight_ms": _to_float(raw.get("avg_flight_ms"), 0.0, 0.0, _MAX_FLIGHT_MS),
        "avg_total_ms": _to_float(raw.get("avg_total_ms"), 0.0, 0.0, 60000.0),
        "pace_ms_per_key": _to_float(raw.get("pace_ms_per_key"), 0.0, 0.0, 10000.0),
        "pause_count": _to_int(raw.get("pause_count"), 0, 0, 128),
        "avg_pause_ms": _to_float(raw.get("avg_pause_ms"), 0.0, 0.0, _MAX_PAUSE_MS),
        "backspace_count": _to_int(raw.get("backspace_count"), 0, 0, 256),
        "long_press_count": _to_int(raw.get("long_press_count"), 0, 0, 256),
        "max_dwell_ms": _to_float(raw.get("max_dwell_ms"), 0.0, 0.0, _MAX_DWELL_MS),
    }


def features_from_payload(payload) -> dict:
    """Extract sanitized aggregate features from either {features: ...} or {events: ...}.
    Raw events are discarded immediately and never stored or logged.
    """
    if not isinstance(payload, dict):
        return empty_features()
    if isinstance(payload.get("features"), dict):
        return normalize_features(payload["features"])
    if isinstance(payload.get("events"), list):
        return extract_features(payload["events"])
    return empty_features()


def verify_pow(payload_str: str, nonce: int, difficulty: int = None) -> tuple[bool, str]:
    """Verify a client-supplied Proof-of-Work nonce.
    Returns (is_valid, hash_hex).
    """
    difficulty = Config.POW_DIFFICULTY if difficulty is None else difficulty
    candidate = f"{payload_str}{nonce}".encode("utf-8")
    digest = hashlib.sha256(candidate).hexdigest()
    return digest.startswith("0" * difficulty), digest


def extract_features(events: list) -> dict:
    """Turn a raw keydown/keyup event list into aggregate timing features.
    Must stay identical to frontend/src/hooks/useKeystroke.js -> extractFeatures.
    """
    if not events:
        return empty_features()

    filtered = [
        e for e in events
        if isinstance(e, dict)
        and e.get("key") not in _IGNORED_KEYS
        and e.get("type") in ("down", "up")
        and isinstance(e.get("t"), (int, float))
        and not isinstance(e.get("t"), bool)
    ]
    if not filtered:
        return empty_features()

    downs = {}
    dwell_times = []
    flight_times = []
    pause_times = []
    last_char_up = None
    last_any_up = None
    prev_char_event_t = None
    active_span = 0.0
    backspace_count = 0
    long_press_count = 0
    max_dwell_ms = 0.0
    saw_correction = False

    ordered = sorted(filtered, key=lambda e: float(e["t"]))

    for e in ordered:
        etype = e["type"]
        t = float(e["t"])
        key = str(e.get("key", ""))
        is_correction = key in _CORRECTION_KEYS

        if etype == "down":
            if last_any_up is not None:
                pause_gap = t - last_any_up
                if _PAUSE_THRESHOLD_MS <= pause_gap < _MAX_PAUSE_MS:
                    pause_times.append(pause_gap)

            if is_correction:
                backspace_count += 1
                saw_correction = True
                if key not in downs:
                    downs[key] = t
            else:
                if prev_char_event_t is not None and t > prev_char_event_t:
                    active_span += min(t - prev_char_event_t, _MAX_GAP_MS)
                prev_char_event_t = t

                if key not in downs:
                    downs[key] = t
                if last_char_up is not None and not saw_correction:
                    flight = t - last_char_up
                    if 0 <= flight < _MAX_FLIGHT_MS:
                        flight_times.append(flight)

        elif etype == "up":
            if is_correction:
                downs.pop(key, None)
                last_any_up = t
            else:
                if prev_char_event_t is not None and t > prev_char_event_t:
                    active_span += min(t - prev_char_event_t, _MAX_GAP_MS)
                prev_char_event_t = t

                if key in downs:
                    dwell = t - downs[key]
                    if 0 <= dwell < _MAX_DWELL_MS:
                        dwell_times.append(min(dwell, _DWELL_CAP_FOR_SUSTAINED_MS))
                        if dwell > max_dwell_ms:
                            max_dwell_ms = dwell
                        if dwell >= _LONG_PRESS_THRESHOLD_MS:
                            long_press_count += 1
                    del downs[key]
                last_char_up = t
                last_any_up = t
                saw_correction = False

    key_count = len(dwell_times)
    # Winsorize a single accidental long press so one slip doesn't lock out a legitimate user;
    # keep full dwell (up to 2500ms) when multiple sustained long presses occur.
    if long_press_count == 1 and key_count >= 3:
        effective_dwells = [min(d, _DWELL_CAP_FOR_SINGLE_OUTLIER_MS) for d in dwell_times]
    else:
        effective_dwells = dwell_times

    avg_dwell = sum(effective_dwells) / key_count if key_count else 0.0
    avg_flight = sum(flight_times) / len(flight_times) if flight_times else 0.0
    pause_count = len(pause_times)
    avg_pause = sum(pause_times) / pause_count if pause_count else 0.0

    non_pause_flight = sum(min(f, _PAUSE_THRESHOLD_MS) for f in flight_times)
    pace_ms_per_key = (sum(effective_dwells) + non_pause_flight) / key_count if key_count else 0.0

    return {
        "key_count": key_count,
        "avg_dwell_ms": round(avg_dwell, 2),
        "avg_flight_ms": round(avg_flight, 2),
        "avg_total_ms": round(active_span, 2),
        "pace_ms_per_key": round(pace_ms_per_key, 2),
        "pause_count": pause_count,
        "avg_pause_ms": round(avg_pause, 2),
        "backspace_count": backspace_count,
        "long_press_count": long_press_count,
        "max_dwell_ms": round(max_dwell_ms, 2),
    }


def _component_ratios(sample: dict, profile: dict) -> dict:
    def safe_sym_ratio(a, b, floor):
        a_f = float(a or 0.0)
        b_f = float(b or 0.0)
        denom = max(min(abs(a_f), abs(b_f)), floor)
        return (a_f - b_f) / denom

    d_dwell = safe_sym_ratio(sample.get("avg_dwell_ms", 0.0), profile.get("avg_dwell_ms", 0.0), 25.0)
    prof_flight = float(profile.get("avg_flight_ms") or 0.0)
    samp_flight = float(sample.get("avg_flight_ms") or 0.0)
    if prof_flight > 0 and samp_flight > 0:
        d_flight = safe_sym_ratio(samp_flight, prof_flight, 25.0)
    else:
        d_flight = 0.0

    prof_pace = float(profile.get("pace_ms_per_key") or 0.0)
    samp_pace = float(sample.get("pace_ms_per_key") or 0.0)
    backspaces = int(sample.get("backspace_count") or 0)

    # Infer pace for legacy rows that have valid dwell + flight stored before v2 schema
    if prof_pace <= 0 and float(profile.get("avg_dwell_ms") or 0.0) > 0 and prof_flight > 0:
        prof_pace = float(profile.get("avg_dwell_ms") or 0.0) + min(prof_flight, _PAUSE_THRESHOLD_MS)

    if prof_pace > 0 and samp_pace > 0:
        d_pace = safe_sym_ratio(samp_pace, prof_pace, 40.0)
    else:
        # Fallback for profiles without flight/pace data
        prof_total = float(profile.get("avg_total_ms") or 0)
        samp_total = float(sample.get("avg_total_ms") or 0)
        if (prof_total > 15000.0 and samp_total <= 15000.0) or backspaces > 0:
            d_pace = 0.0
        else:
            d_pace = safe_sym_ratio(samp_total, prof_total, 200.0)

    key_cnt = max(int(sample.get("key_count") or 0), 1)
    samp_pause_rate = int(sample.get("pause_count") or 0) / key_cnt
    prof_pause_rate = float(profile.get("pause_rate") or 0.0)
    d_pause = (samp_pause_rate - prof_pause_rate) / max(prof_pause_rate, 0.25)
    if backspaces > 0:
        d_pause *= 0.35
    d_pause = max(-1.5, min(1.5, d_pause))

    return {
        "d_dwell": d_dwell,
        "d_flight": d_flight,
        "d_pace": d_pace,
        "d_pause": d_pause,
    }


def compare_to_profile(sample: dict, profile: dict) -> float:
    """Normalized Euclidean distance between a new typing sample and the
    user's stored baseline profile. Larger = more different = more suspicious.
    Long presses never reduce distance or act as proof of identity.
    """
    r = _component_ratios(sample, profile)
    distance = math.sqrt(
        r["d_dwell"] ** 2
        + r["d_flight"] ** 2
        + r["d_pace"] ** 2
        + (0.5 * r["d_pause"]) ** 2
    )
    return round(distance, 4)


def is_suspicious(distance: float) -> bool:
    return distance >= Config.KEYSTROKE_SUSPICION_THRESHOLD


def evaluate_keystroke(sample: dict, profile: dict | None) -> dict:
    """Evaluate a login typing sample against an enrolled profile.
    Returns outcome metadata supporting match, uncertain (retry/fallback),
    suspicious (block), or automatic fallback when profile/sample unavailable.
    """
    key_count = int(sample.get("key_count") or 0)
    backspace_count = int(sample.get("backspace_count") or 0)
    pause_count = int(sample.get("pause_count") or 0)
    long_press_count = int(sample.get("long_press_count") or 0)
    max_dwell_ms = float(sample.get("max_dwell_ms") or 0.0)

    long_press_detected = long_press_count > 0 or max_dwell_ms >= _LONG_PRESS_THRESHOLD_MS
    typo_detected = backspace_count > 0
    pause_detected = pause_count > 0

    if profile is None:
        clean_for_enroll = key_count >= 3 and not long_press_detected and backspace_count <= 1
        return {
            "status": "fallback",
            "fallback_reason": "profile_unavailable",
            "distance": None,
            "is_suspicious": False,
            "long_press_detected": long_press_detected,
            "typo_detected": typo_detected,
            "pause_detected": pause_detected,
            "reasons": ["profile_unavailable"],
            "should_update_profile": clean_for_enroll,
        }

    if key_count < 3:
        # Insufficient keystrokes (e.g. autofill/paste or single long key press):
        # fall back rather than treating minimal/long input as biometric identity.
        reasons = ["insufficient_typing_sample"]
        if long_press_detected:
            reasons.append("unusually_long_key_press")
        return {
            "status": "fallback",
            "fallback_reason": "insufficient_typing_sample",
            "distance": None,
            "is_suspicious": False,
            "long_press_detected": long_press_detected,
            "typo_detected": typo_detected,
            "pause_detected": pause_detected,
            "reasons": reasons,
            "should_update_profile": False,
        }

    ratios = _component_ratios(sample, profile)
    distance = round(
        math.sqrt(
            ratios["d_dwell"] ** 2
            + ratios["d_flight"] ** 2
            + ratios["d_pace"] ** 2
            + (0.5 * ratios["d_pause"]) ** 2
        ),
        4,
    )
    core_distance = math.sqrt(ratios["d_dwell"] ** 2 + ratios["d_flight"] ** 2)

    uncertain_th = Config.KEYSTROKE_UNCERTAINTY_THRESHOLD
    suspicion_th = Config.KEYSTROKE_SUSPICION_THRESHOLD

    reasons = []
    if long_press_detected:
        reasons.append("unusually_long_key_press")
    if pause_count >= 2:
        reasons.append("extended_typing_pauses")
    if distance >= uncertain_th:
        reasons.append("typing_rhythm_deviation")

    if distance >= suspicion_th:
        # Protect ordinary typos only when core dwell/flight timing stays near baseline
        # and there are no repeated long-press anomalies.
        if typo_detected and core_distance < 1.85 and long_press_count == 0:
            status = "uncertain" if core_distance >= uncertain_th else "match"
            return {
                "status": status,
                "fallback_reason": None,
                "distance": distance,
                "is_suspicious": False,
                "long_press_detected": long_press_detected,
                "typo_detected": typo_detected,
                "pause_detected": pause_detected,
                "reasons": reasons,
                "should_update_profile": False,
            }
        return {
            "status": "suspicious",
            "fallback_reason": None,
            "distance": distance,
            "is_suspicious": True,
            "long_press_detected": long_press_detected,
            "typo_detected": typo_detected,
            "pause_detected": pause_detected,
            "reasons": reasons,
            "should_update_profile": False,
        }

    # A long press by itself never counts as proof of identity / biometric match.
    if distance >= uncertain_th or long_press_detected:
        return {
            "status": "uncertain",
            "fallback_reason": None,
            "distance": distance,
            "is_suspicious": False,
            "long_press_detected": long_press_detected,
            "typo_detected": typo_detected,
            "pause_detected": pause_detected,
            "reasons": reasons,
            "should_update_profile": False,
        }

    should_update = (not long_press_detected) and (backspace_count == 0) and (pause_count <= 1)
    return {
        "status": "match",
        "fallback_reason": None,
        "distance": distance,
        "is_suspicious": False,
        "long_press_detected": False,
        "typo_detected": typo_detected,
        "pause_detected": pause_detected,
        "reasons": reasons,
        "should_update_profile": should_update,
    }


def _get_fernet() -> Fernet:
    secret = (Config.KEYSTROKE_ENCRYPTION_KEY or Config.SECRET_KEY or "dev-only-insecure-key").encode("utf-8")
    key = base64.urlsafe_b64encode(hashlib.sha256(secret).digest())
    return Fernet(key)


def build_profile_from_sample(sample: dict) -> dict:
    """Create the minimum baseline timing profile dict from an enrollment sample."""
    key_cnt = max(int(sample.get("key_count") or 0), 1)
    return {
        "v": 2,
        "avg_dwell_ms": round(float(sample.get("avg_dwell_ms") or 0.0), 2),
        "avg_flight_ms": round(float(sample.get("avg_flight_ms") or 0.0), 2),
        "avg_total_ms": round(float(sample.get("avg_total_ms") or 0.0), 2),
        "pace_ms_per_key": round(float(sample.get("pace_ms_per_key") or 0.0), 2),
        "pause_rate": round(int(sample.get("pause_count") or 0) / key_cnt, 4),
        "sample_count": 1,
    }


def update_profile_rolling(profile: dict, sample: dict) -> dict:
    """Refine a baseline profile with a clean login sample via rolling average."""
    n = max(int(profile.get("sample_count") or 1), 1)
    key_cnt = max(int(sample.get("key_count") or 0), 1)

    new_dwell = (float(profile.get("avg_dwell_ms") or 0.0) * n + float(sample.get("avg_dwell_ms") or 0.0)) / (n + 1)
    new_flight = (float(profile.get("avg_flight_ms") or 0.0) * n + float(sample.get("avg_flight_ms") or 0.0)) / (n + 1)

    prof_total = float(profile.get("avg_total_ms") or 0.0)
    samp_total = float(sample.get("avg_total_ms") or 0.0)
    if prof_total > 15000.0 and samp_total <= 15000.0:
        new_total = samp_total
    else:
        new_total = (prof_total * n + samp_total) / (n + 1)

    prof_pace = float(profile.get("pace_ms_per_key") or 0.0)
    samp_pace = float(sample.get("pace_ms_per_key") or 0.0)
    new_pace = samp_pace if prof_pace <= 0 else (prof_pace * n + samp_pace) / (n + 1)

    prof_pause = float(profile.get("pause_rate") or 0.0)
    samp_pause = int(sample.get("pause_count") or 0) / key_cnt
    new_pause = (prof_pause * n + samp_pause) / (n + 1)

    return {
        "v": 2,
        "avg_dwell_ms": round(new_dwell, 2),
        "avg_flight_ms": round(new_flight, 2),
        "avg_total_ms": round(new_total, 2),
        "pace_ms_per_key": round(new_pace, 2),
        "pause_rate": round(new_pause, 4),
        "sample_count": n + 1,
    }


def protect_profile(profile: dict) -> str:
    """Encrypt and authenticate the minimum biometric timing profile for storage."""
    minimal = {
        "v": 2,
        "avg_dwell_ms": round(float(profile.get("avg_dwell_ms") or 0.0), 2),
        "avg_flight_ms": round(float(profile.get("avg_flight_ms") or 0.0), 2),
        "avg_total_ms": round(float(profile.get("avg_total_ms") or 0.0), 2),
        "pace_ms_per_key": round(float(profile.get("pace_ms_per_key") or 0.0), 2),
        "pause_rate": round(float(profile.get("pause_rate") or 0.0), 4),
        "sample_count": max(int(profile.get("sample_count") or 1), 1),
    }
    raw = json.dumps(minimal, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return _get_fernet().encrypt(raw).decode("utf-8")


def unprotect_profile(row: dict | None) -> dict | None:
    """Decrypt a stored biometric profile row; returns None if missing or tampered."""
    if not isinstance(row, dict):
        return None
    blob = row.get("protected_profile")
    if blob:
        try:
            decrypted = _get_fernet().decrypt(blob.encode("utf-8"))
            data = json.loads(decrypted.decode("utf-8"))
            if not isinstance(data, dict) or "avg_dwell_ms" not in data:
                return None
            return {
                "avg_dwell_ms": float(data.get("avg_dwell_ms") or 0.0),
                "avg_flight_ms": float(data.get("avg_flight_ms") or 0.0),
                "avg_total_ms": float(data.get("avg_total_ms") or 0.0),
                "pace_ms_per_key": float(data.get("pace_ms_per_key") or 0.0),
                "pause_rate": float(data.get("pause_rate") or 0.0),
                "sample_count": max(int(data.get("sample_count") or row.get("sample_count") or 1), 1),
            }
        except (InvalidToken, ValueError, TypeError):
            return None

    # Legacy plaintext row support (upgraded to encrypted storage on next clean login)
    if float(row.get("avg_dwell_ms") or 0.0) > 0:
        return {
            "avg_dwell_ms": float(row.get("avg_dwell_ms") or 0.0),
            "avg_flight_ms": float(row.get("avg_flight_ms") or 0.0),
            "avg_total_ms": float(row.get("avg_total_ms") or 0.0),
            "pace_ms_per_key": float(row.get("pace_ms_per_key") or 0.0),
            "pause_rate": float(row.get("pause_rate") or 0.0),
            "sample_count": max(int(row.get("sample_count") or 1), 1),
        }
    return None


def _fallback_serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(Config.SECRET_KEY, salt=_FALLBACK_SALT)


def create_fallback_token(user_id: int, email: str) -> str:
    """Issue a short-lived signed token allowing password fallback after an uncertain match."""
    return _fallback_serializer().dumps({"uid": int(user_id), "email": email.strip().lower()})


def verify_fallback_token(token: str, user_id: int, email: str) -> bool:
    if not token or not isinstance(token, str):
        return False
    try:
        data = _fallback_serializer().loads(token, max_age=Config.KEYSTROKE_FALLBACK_TOKEN_TTL)
        return (
            isinstance(data, dict)
            and data.get("uid") == int(user_id)
            and data.get("email") == email.strip().lower()
        )
    except (BadSignature, SignatureExpired, TypeError, ValueError):
        return False


def mask_email(email: str) -> str:
    """Mask unrecognized email attempts in logs to avoid leaking accidental password input."""
    cleaned = (email or "").strip()
    if "@" not in cleaned:
        return "[redacted]"
    local, domain = cleaned.split("@", 1)
    if len(local) <= 2:
        masked_local = local[:1] + "***"
    else:
        masked_local = local[:2] + "***"
    return f"{masked_local}@{domain}"


def payload_for_pow(sample: dict, email: str) -> str:
    """Deterministic string used as the PoW input.
    The frontend (useKeystroke.js -> solvePow) MUST build this exact same string.
    """
    return (
        f"email={email}"
        f"|key_count={int(sample.get('key_count', 0))}"
        f"|avg_dwell_ms={float(sample.get('avg_dwell_ms', 0.0)):.2f}"
        f"|avg_flight_ms={float(sample.get('avg_flight_ms', 0.0)):.2f}"
        f"|avg_total_ms={float(sample.get('avg_total_ms', 0.0)):.2f}"
        f"|pause_count={int(sample.get('pause_count', 0))}"
        f"|avg_pause_ms={float(sample.get('avg_pause_ms', 0.0)):.2f}"
        f"|backspace_count={int(sample.get('backspace_count', 0))}"
        f"|long_press_count={int(sample.get('long_press_count', 0))}"
    )
