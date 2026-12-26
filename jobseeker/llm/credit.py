"""How much AI writing may cost, and the switch that allows it at all.

The applicant says how much credit their AI account holds. Every call first sets
aside the most it could cost, then gives back what it did not use, so calls made
at the same moment cannot pass the limit together. Writing stops, and templates
take over, while there is still a little credit left.

This is JobSeeker's own count. The services do not tell an ordinary key what the
account holds, so spending by other apps on the same account is not seen.

Money is whole millionths of a dollar. Adding up fractions drifts.
"""

from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from ..db import Database

KEY = "ai_credit"
MICRO = 1_000_000
MOST = 1000                 # dollars. A slip of the finger should not allow more
DEFAULT_KEEP = 1 * MICRO

# Dollars per million tokens (read, written), from
# https://developers.openai.com/api/docs/pricing, December 2026. Reading is
# listed with the 25% added for storing a prompt in the cache, the dearest case.
PRICES = {
    "gpt-6.1-terra": (1.25, 5.0),
    "gpt-6-luna": (0.125, 0.5),
    "gpt-6-sol": (2.5, 10.0),
    "gpt-6.1-sol": (2.5, 10.0),
    "gpt-6.2-sol": (2.5, 10.0),
}
# For a model that is not listed: high on purpose, so it stops early, not late.
UNKNOWN_PRICE = (12.5, 50.0)
# Before anything has been written, what one application is expected to cost.
GUESS_PER_APPLICATION = 50_000


def _today() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def cost(model: str, read: int, written: int) -> int:
    into, out = PRICES.get(model, UNKNOWN_PRICE)
    return math.ceil(read * into + written * out)


def most_it_could_cost(model: str, prompt: str, max_written: int) -> int:
    # A token is never less than one byte, and close to four in English. Two is
    # a safe floor for a prompt in English with some code and links in it.
    return cost(model, len(prompt.encode()) // 2 + 200, max_written)


def _load(db: "Database") -> dict[str, Any]:
    stored = json.loads(db.get_setting(KEY, "{}") or "{}")
    return {"on": False, "left": 0, "keep": DEFAULT_KEEP, **stored}


def allowed(db: "Database") -> bool:
    state = _load(db)
    return bool(state["on"]) and state["left"] > state["keep"]


def take(db: "Database", amount: int) -> bool:
    """Set aside the most a call could cost. False when it does not fit."""
    with db.tx():
        state = _load(db)
        if not state["on"] or state["left"] - amount < state["keep"]:
            return False
        _spend(db, state, amount)
    return True


def settle(db: "Database", taken: int, used: int) -> None:
    """Swap what was set aside for what the call really cost."""
    with db.tx():
        _spend(db, _load(db), used - taken)


def _spend(db: "Database", state: dict[str, Any], amount: int) -> None:
    db.set_setting(KEY, json.dumps({**state, "left": state["left"] - amount}))
    day = f"ai_spent:{_today()}"
    db.set_setting(day, str(int(db.get_setting(day, "0") or 0) + amount))


def _money(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= MOST:
        raise ValueError(f"{name} must be an amount from 0 to {MOST}")
    return round(value * MICRO)


def save(db: "Database", changes: dict[str, Any], *, has_key: bool) -> None:
    unknown = set(changes) - {"on", "left", "keep"}
    if unknown:
        raise ValueError(f"unknown setting: {', '.join(sorted(unknown))}")
    with db.tx():
        state = _load(db)
        if "left" in changes:
            state["left"] = _money(changes["left"], "the credit")
        if "keep" in changes:
            state["keep"] = _money(changes["keep"], "the amount to keep")
        if "on" in changes:
            if not isinstance(changes["on"], bool):
                raise ValueError("on must be true or false")
            if changes["on"] and not has_key:
                raise ValueError("add an OpenAI key first")
            if changes["on"] and state["left"] <= state["keep"]:
                raise ValueError("enter your credit first. It has to be more than the amount to keep")
            state["on"] = changes["on"]
        db.set_setting(KEY, json.dumps(state))


def report(db: "Database") -> dict[str, Any]:
    """Everything the AI credit page shows, in dollars."""
    state = _load(db)
    month = int(
        db.scalar(
            "SELECT COALESCE(SUM(CAST(value AS INTEGER)), 0) FROM settings WHERE key LIKE ?",
            (f"ai_spent:{_today()[:7]}-%",),
        )
    )
    ever = int(
        db.scalar(
            "SELECT COALESCE(SUM(CAST(value AS INTEGER)), 0) FROM settings WHERE key LIKE 'ai_spent:%'"
        )
    )
    written = int(
        db.scalar(
            "SELECT COUNT(*) FROM applications WHERE generator LIKE 'openai:%' OR generator LIKE 'claude:%'"
        )
    )
    # A handful is needed before an average means anything.
    counted = written >= 5 and ever > 0
    each = max(1, ever // written) if counted else GUESS_PER_APPLICATION
    return {
        "on": bool(state["on"]),
        "left": state["left"] / MICRO,
        "keep": state["keep"] / MICRO,
        "spent_today": int(db.get_setting(f"ai_spent:{_today()}", "0") or 0) / MICRO,
        "spent_month": month / MICRO,
        "per_application": each / MICRO,
        "counted": counted,
        "applications_left": max(0, state["left"] - state["keep"]) // each,
    }
