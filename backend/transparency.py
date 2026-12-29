"""Shared validation & normalization helpers for Campaign Step 2 Transparency Plan."""

from datetime import datetime
import json
from typing import Any


def validate_transparency_plan(
    raw_plan: Any,
    goal_amount: float,
) -> tuple[dict[str, Any] | None, str | None, str | None]:
    """Validate optional Step 2 allocations & chronological milestones.

    Returns (normalized_dict_or_none, json_string_or_none, error_message_or_none).
    """
    if raw_plan in (None, ""):
        return None, None, None
    if isinstance(raw_plan, str):
        try:
            raw_plan = json.loads(raw_plan)
        except ValueError:
            return None, None, "Transparency plan payload must be valid JSON."
    if not isinstance(raw_plan, dict):
        return None, None, "Transparency plan must be an object with allocations and milestones."

    raw_allocs = raw_plan.get("allocations") or []
    raw_milestones = raw_plan.get("milestones") or []
    if not isinstance(raw_allocs, list) or not isinstance(raw_milestones, list):
        return None, None, "Transparency allocations and milestones must be lists."

    if len(raw_allocs) > 25:
        return None, None, "A maximum of 25 fund allocation items is allowed."
    if len(raw_milestones) > 20:
        return None, None, "A maximum of 20 milestone entries is allowed."

    seen_names: set[str] = set()
    clean_allocs: list[dict[str, Any]] = []
    total_allocated = 0.0

    for idx, item in enumerate(raw_allocs):
        if not isinstance(item, dict):
            return None, None, f"Allocation item #{idx + 1} must be an object."
        name = str(item.get("expense_name") or item.get("name") or "").strip()
        if len(name) < 2 or len(name) > 120:
            return None, None, f"Allocation expense name #{idx + 1} must be 2 to 120 characters."
        key = name.casefold()
        if key in seen_names:
            return None, None, f"Duplicate fund allocation expense '{name}' is not allowed."
        seen_names.add(key)

        try:
            amount = round(float(item.get("amount")), 2)
        except (TypeError, ValueError):
            return None, None, f"Allocation '{name}' requires a valid INR amount."
        if amount <= 0 or amount > 10_000_000:
            return None, None, f"Allocation '{name}' amount must be between ₹1 and ₹1,00,00,000."

        total_allocated = round(total_allocated + amount, 2)
        clean_allocs.append(
            {
                "id": str(item.get("id") or f"alloc-{idx + 1}"),
                "expense_name": name,
                "amount": amount,
            }
        )

    clean_milestones: list[dict[str, Any]] = []
    for idx, m in enumerate(raw_milestones):
        if not isinstance(m, dict):
            return None, None, f"Milestone #{idx + 1} must be an object."
        title = str(m.get("title") or "").strip()
        if len(title) < 3 or len(title) > 120:
            return None, None, f"Milestone title #{idx + 1} must be 3 to 120 characters."

        date_str = str(m.get("target_date") or m.get("date") or "").strip()
        try:
            parsed_dt = datetime.strptime(date_str, "%Y-%m-%d")
        except ValueError:
            return None, None, f"Milestone '{title}' requires a valid completion date (YYYY-MM-DD)."
        if parsed_dt.year < 2020 or parsed_dt.year > 2100:
            return None, None, f"Milestone '{title}' date must be between 2020 and 2100."

        desc = str(m.get("description") or "").strip()
        if len(desc) > 400:
            return None, None, f"Milestone '{title}' description cannot exceed 400 characters."

        clean_milestones.append(
            {
                "id": str(m.get("id") or f"ms-{idx + 1}"),
                "title": title,
                "target_date": date_str,
                "description": desc,
            }
        )

    clean_milestones.sort(key=lambda item: (item["target_date"], item["title"].casefold()))

    if not clean_allocs and not clean_milestones:
        return None, None, None

    goal_val = round(float(goal_amount or 0), 2)
    remaining = round(goal_val - total_allocated, 2)
    normalized = {
        "allocations": clean_allocs,
        "milestones": clean_milestones,
        "total_allocated_inr": total_allocated,
        "remaining_inr": remaining,
        "exceeds_goal": bool(goal_val > 0 and total_allocated > goal_val),
    }
    return normalized, json.dumps(normalized), None


def parse_transparency_plan(raw_json: Any) -> dict[str, Any] | None:
    """Safely deserialize stored campaign transparency_plan_json into response dict."""
    if not raw_json:
        return None
    if isinstance(raw_json, dict):
        return raw_json
    try:
        parsed = json.loads(str(raw_json))
        return parsed if isinstance(parsed, dict) else None
    except ValueError:
        return None
