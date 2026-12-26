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

# Dollars per million tokens (read, written), December 2026, from
# https://developers.openai.com/api/docs/pricing and
# https://platform.claude.com/docs/en/about-claude/pricing. Reading is listed at
# the dearest case: OpenAI adds 25% for storing a prompt in its cache, and Haiku
# costs more for long prompts. A model that is not here is not called at all,
# because a limit means nothing when the price is a guess.
PRICES = {
    "gpt-6.1-terra": (1.25, 5.0),
    "gpt-6-luna": (0.125, 0.5),
    "gpt-6-sol": (2.5, 10.0),
    "gpt-6.1-sol": (2.5, 10.0),
    "gpt-6.2-sol": (2.5, 10.0),
    "claude-sonnet-5": (2.0, 10.0),
    "claude-sonnet-5-6": (2.0, 10.0),
    "claude-haiku-5-5": (0.5, 2.5),
    "claude-opus-5-6": (4.0, 20.0),
}
# Before anything has been written, what one application is expected to cost.
GUESS_PER_APPLICATION = 50_000


def _today() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def cost(model: str, read: int, written: int) -> int:
    into, out = PRICES[model]
    return math.ceil(read * into + written * out)


def most_it_could_cost(model: str, prompt: str, max_written: int) -> int:
    # A token is never less than one byte, so the bytes are the most it can be.
    return cost(model, len(prompt.encode()) + 200, max_written)


def _load(db: "Database") -> dict[str, Any]:
    stored = json.loads(db.get_setting(KEY, "{}") or "{}")
    return {"on": False, "left": 0, "keep": DEFAULT_KEEP, "entry": 1, **stored}


def allowed(db: "Database") -> bool:
    state = _load(db)
    return bool(state["on"]) and state["left"] > state["keep"]


def take(db: "Database", amount: int) -> int:
    """Set aside the most a call could cost. 0 when it does not fit.

    The number returned says which typed in balance it came from, for `settle`.
    """
    with db.tx():
        state = _load(db)
        if not state["on"] or state["left"] - amount < state["keep"]:
            return 0
        _spend(db, state, amount, amount)
    return int(state["entry"])


def settle(db: "Database", entry: int, taken: int, used: int) -> None:
    """Swap what was set aside for what the call really cost."""
    with db.tx():
        state = _load(db)
        # A balance typed in meanwhile never had the amount set aside taken off,
        # so giving it back would add money that is not there.
        off = used - taken if state["entry"] == entry else used
        _spend(db, state, off, used - taken)


def _spend(db: "Database", state: dict[str, Any], off: int, amount: int) -> None:
    db.set_setting(KEY, json.dumps({**state, "left": state["left"] - off}))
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
            state["entry"] += 1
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
