"""Currency configuration, explicit USD<->INR conversion, Indian numbering, and safe schema migration.

Design guarantees:
- New campaigns and donations default to 'INR'.
- Pre-existing historical records created before the currency column existed are preserved
  in-place and explicitly tagged 'USD' during schema migration (never silently relabeled as INR
  and never mutated in-place).
- All USD <-> INR conversions use the explicit Config.USD_TO_INR_RATE multiplier.
"""

from flask import current_app

from config import Config
from db import get_db

SUPPORTED_CURRENCIES = ("INR", "USD")
ACTIVE_PAYMENT_CURRENCIES = ("INR",)

_CURRENCY_SCHEMA_VERIFIED = False


def ensure_currency_schema():
    """Idempotently add currency columns, tagging pre-existing rows as legacy 'USD' first."""
    global _CURRENCY_SCHEMA_VERIFIED
    try:
        if current_app.config.get("TESTING"):
            return
    except RuntimeError:
        pass
    if _CURRENCY_SCHEMA_VERIFIED:
        return

    conn = None
    try:
        conn = get_db()
        with conn.cursor() as cur:
            for table, after_col in (("campaigns", "current_amount"), ("donations", "amount")):
                cur.execute(f"SHOW COLUMNS FROM {table} LIKE 'currency'")
                if not cur.fetchone():
                    # Tag pre-existing rows as 'USD' first so historical numbers keep their true unit,
                    # then change column default to 'INR' for all new inserts.
                    cur.execute(
                        f"ALTER TABLE {table} ADD COLUMN currency VARCHAR(3) NOT NULL DEFAULT 'USD' AFTER {after_col}"
                    )
                    cur.execute(
                        f"ALTER TABLE {table} MODIFY COLUMN currency VARCHAR(3) NOT NULL DEFAULT 'INR'"
                    )
        conn.commit()
        _CURRENCY_SCHEMA_VERIFIED = True
    except Exception:
        if conn:
            conn.rollback()
    finally:
        if conn:
            conn.close()


def normalize_currency(raw, default=None):
    code = (raw or default or Config.DEFAULT_CURRENCY or "INR").strip().upper()
    return code


def format_indian_number(value, decimals=None):
    """Format a number using Indian digit grouping (e.g. 1,50,000 or 1,50,000.50)."""
    num = float(value or 0)
    neg = num < 0
    num = abs(num)

    if decimals is None:
        if abs(num - round(num)) < 1e-6:
            num_str = f"{int(round(num))}"
            frac = ""
        else:
            num_str, frac = f"{num:.2f}".split(".")
            frac = f".{frac}"
    elif decimals == 0:
        num_str = f"{int(round(num))}"
        frac = ""
    else:
        num_str, frac = f"{num:.{int(decimals)}f}".split(".")
        frac = f".{frac}"

    if len(num_str) <= 3:
        grouped = num_str
    else:
        last3 = num_str[-3:]
        rest = num_str[:-3]
        chunks = []
        while len(rest) > 2:
            chunks.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            chunks.append(rest)
        grouped = ",".join(reversed(chunks)) + "," + last3

    return f"{'-' if neg else ''}{grouped}{frac}"


def format_inr(value, decimals=2):
    return f"₹{format_indian_number(value, decimals=decimals)}"


def convert_amount(amount, from_currency, to_currency):
    """Convert explicitly between USD and INR using Config.USD_TO_INR_RATE."""
    amt = float(amount or 0)
    src = normalize_currency(from_currency, "INR")
    dst = normalize_currency(to_currency, "INR")
    if src == dst:
        return round(amt, 2)
    rate = float(Config.USD_TO_INR_RATE or 85.0)
    if src == "USD" and dst == "INR":
        return round(amt * rate, 2)
    if src == "INR" and dst == "USD":
        return round(amt / rate, 2)
    raise ValueError(f"Unsupported currency conversion: {src} -> {dst}")


def to_inr(amount, source_currency="INR"):
    return convert_amount(amount, source_currency, "INR")


def to_usd(amount, source_currency="INR"):
    """Exact high-precision USD conversion for ML scoring calibrated on USD ranges."""
    amt = float(amount or 0)
    src = normalize_currency(source_currency, "INR")
    if src == "USD":
        return amt
    rate = float(Config.USD_TO_INR_RATE or 85.0)
    if src == "INR":
        return round(amt / rate, 4)
    raise ValueError(f"Unsupported currency for USD normalization: {src}")


def enrich_campaign_amounts(c):
    """Preserve original stored currency & amounts while exposing converted INR values for display."""
    stored_currency = normalize_currency(c.get("currency"), "INR")
    goal = float(c.get("goal_amount") or 0)
    current = float(c.get("current_amount") or 0)
    c["currency"] = stored_currency
    c["goal_amount"] = goal
    c["current_amount"] = current
    c["goal_amount_inr"] = to_inr(goal, stored_currency)
    c["current_amount_inr"] = to_inr(current, stored_currency)
    c["display_currency"] = "INR"
    if stored_currency != "INR":
        c["exchange_rate"] = float(Config.USD_TO_INR_RATE)
    return c


def enrich_donation_amounts(d):
    """Preserve original stored currency & amount while exposing converted INR values for display."""
    stored_currency = normalize_currency(d.get("currency"), "INR")
    amt = float(d.get("amount") or 0)
    d["currency"] = stored_currency
    d["amount"] = amt
    d["amount_inr"] = to_inr(amt, stored_currency)
    d["display_currency"] = "INR"
    if stored_currency != "INR":
        d["exchange_rate"] = float(Config.USD_TO_INR_RATE)
    return d
