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

import hashlib
import math
from config import Config


def verify_pow(payload_str: str, nonce: int, difficulty: int = None) -> tuple[bool, str]:
    """Verify a client-supplied Proof-of-Work nonce.
    Returns (is_valid, hash_hex).
    """
    difficulty = difficulty or Config.POW_DIFFICULTY
    candidate = f"{payload_str}{nonce}".encode("utf-8")
    digest = hashlib.sha256(candidate).hexdigest()
    return digest.startswith("0" * difficulty), digest


def extract_features(events: list) -> dict:
    """Turn a raw keydown/keyup event list into dwell/flight timing features."""
    if not events:
        return {"key_count": 0, "avg_dwell_ms": 0.0, "avg_flight_ms": 0.0, "avg_total_ms": 0.0}

    downs = {}
    dwell_times = []
    flight_times = []
    last_up_time = None
    ordered = sorted(events, key=lambda e: e.get("t", 0))

    for e in ordered:
        etype = e.get("type")
        t = float(e.get("t", 0))
        key = e.get("key", "")
        if etype == "down":
            downs[key] = t
            if last_up_time is not None:
                flight = t - last_up_time
                if 0 <= flight < 3000:  # sanity bound, ignore idle pauses
                    flight_times.append(flight)
        elif etype == "up":
            if key in downs:
                dwell = t - downs[key]
                if 0 <= dwell < 2000:
                    dwell_times.append(dwell)
                del downs[key]
            last_up_time = t

    key_count = len(dwell_times)
    avg_dwell = sum(dwell_times) / len(dwell_times) if dwell_times else 0.0
    avg_flight = sum(flight_times) / len(flight_times) if flight_times else 0.0
    total_span = (ordered[-1]["t"] - ordered[0]["t"]) if len(ordered) > 1 else 0.0

    return {
        "key_count": key_count,
        "avg_dwell_ms": round(avg_dwell, 2),
        "avg_flight_ms": round(avg_flight, 2),
        "avg_total_ms": round(total_span, 2),
    }


def compare_to_profile(sample: dict, profile: dict) -> float:
    """Normalized Euclidean distance between a new typing sample and the
    user's stored baseline profile. Larger = more different = more suspicious.
    """
    def safe_ratio(a, b):
        b = b if b else 1.0
        return (a - b) / b

    d_dwell = safe_ratio(sample["avg_dwell_ms"], profile["avg_dwell_ms"])
    d_flight = safe_ratio(sample["avg_flight_ms"], profile["avg_flight_ms"])
    d_total = safe_ratio(sample["avg_total_ms"], profile["avg_total_ms"])

    distance = math.sqrt(d_dwell ** 2 + d_flight ** 2 + d_total ** 2)
    return round(distance, 4)


def is_suspicious(distance: float) -> bool:
    return distance >= Config.KEYSTROKE_SUSPICION_THRESHOLD


def payload_for_pow(sample: dict, email: str) -> str:
    """Deterministic string used as the PoW input.
    NOTE: deliberately NOT using json.dumps() here - Python and JavaScript
    format floats differently (e.g. 82.0 -> "82.0" in Python vs "82" in
    JS's JSON.stringify), which would make hashes computed on the two
    sides diverge. A manually pinned, fixed-precision format avoids that
    entirely. The frontend (useKeystroke.js -> solvePow) MUST build this
    exact same string.
    """
    return (
        f"email={email}"
        f"|key_count={sample['key_count']}"
        f"|avg_dwell_ms={sample['avg_dwell_ms']:.2f}"
        f"|avg_flight_ms={sample['avg_flight_ms']:.2f}"
        f"|avg_total_ms={sample['avg_total_ms']:.2f}"
    )
