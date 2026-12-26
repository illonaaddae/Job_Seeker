"""How much JobSeeker may do without being asked.

Kept in the database so the dashboard can change it without a restart. The env
file supplies the starting values, and SEND_ENABLED there stays the master
switch: nothing on this page can turn that on.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from typing import TYPE_CHECKING, Any

from .util import env

if TYPE_CHECKING:
    from .config import Settings
    from .db import Database

KEY = "autopilot"
MAX_DAILY = 25
LOWEST_SCORE = 60


@dataclass(slots=True)
class Autopilot:
    paused: bool = False
    apply_online: bool = False      # press submit on companies' own forms
    auto_approve_score: int = 0     # 0 means a person approves every one
    daily_limit: int = 12
    accept_privacy: bool = False    # tick required privacy notices

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def load(db: "Database", settings: "Settings") -> Autopilot:
    base = Autopilot(
        apply_online=env.get_bool("APPLY_ONLINE", False),
        auto_approve_score=max(0, env.get_int("AUTO_APPROVE_SCORE", 0)),
        daily_limit=settings.daily_send_cap,
    )
    stored = json.loads(db.get_setting(KEY, "{}") or "{}")
    for name, value in stored.items():
        if name in Autopilot.__slots__:
            setattr(base, name, value)
    return base


def save(db: "Database", settings: "Settings", changes: dict[str, Any]) -> Autopilot:
    """Store only what was changed, so env values keep working for the rest."""
    unknown = set(changes) - set(Autopilot.__slots__)
    if unknown:
        raise ValueError(f"unknown setting: {', '.join(sorted(unknown))}")
    for name, value in changes.items():
        if name in {"paused", "apply_online", "accept_privacy"}:
            if not isinstance(value, bool):
                raise ValueError(f"{name} must be true or false")
        elif isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(f"{name} must be a whole number")
    score = changes.get("auto_approve_score", 0)
    if score and not LOWEST_SCORE <= score <= 100:
        raise ValueError(f"the score must be between {LOWEST_SCORE} and 100, or 0 for off")
    if not 1 <= changes.get("daily_limit", 1) <= MAX_DAILY:
        raise ValueError(f"the daily limit must be between 1 and {MAX_DAILY}")

    with db.tx():
        stored = json.loads(db.get_setting(KEY, "{}") or "{}")
        db.set_setting(KEY, json.dumps({**stored, **changes}))
    return load(db, settings)
