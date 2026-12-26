"""One door to whichever AI service is configured.

Letters, form answers, reply drafts and inbox sorting all call `complete()`, so
choosing a service, counting what it costs and switching it off happen in one
place. OpenAI is used when its key is set, Claude when only that key is set, and
neither means the caller falls back to templates or rules.

Both services are called over plain HTTP to keep the engine dependency free.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any

from ..util import env, http, log
from . import credit

if TYPE_CHECKING:
    from ..db import Database

OPENAI_URL = "https://api.openai.com/v1/responses"
OPENAI_DEFAULT_MODEL = "gpt-6.1-terra"
ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"
ANTHROPIC_VERSION = "2023-06-01"
ANTHROPIC_DEFAULT_MODEL = "claude-sonnet-5"

DEFAULT_DAILY_CALLS = 120
# OpenAI counts the model's private reasoning against the output limit, so a
# tight limit can be spent before a word is written. This is the headroom.
REASONING_HEADROOM = 2000

# Order of preference when WRITER is auto.
PROVIDERS = ("openai", "claude")
_KEY_FOR = {"openai": "OPENAI_API_KEY", "claude": "ANTHROPIC_API_KEY"}

# Once a service says the key cannot be used at all, every further call fails
# the same way. Remembering that turns a hundred failing requests into one. It
# expires because balances get topped up, and a long running server should
# notice without a restart.
_UNUSABLE_FOR_SECONDS = 900
_UNUSABLE_MARKERS = (
    "credit balance is too low",
    "invalid x-api-key",
    "authentication_error",
    "permission_error",
    "insufficient_quota",
    "invalid_api_key",
    "incorrect api key",
)
_unusable: dict[str, float] = {}
_ledger: "Database | None" = None


class Unavailable(RuntimeError):
    """No AI service may be called right now: none set, switched off, or capped."""


@dataclass(slots=True)
class Completion:
    text: str
    tokens: int
    label: str      # "openai:model", stored next to whatever it wrote


def set_ledger(db: "Database | None") -> None:
    """Where the daily call count is kept, so the limit survives a restart."""
    global _ledger
    _ledger = db


def reset() -> None:
    """Forget remembered failures and the ledger. For tests."""
    _unusable.clear()
    set_ledger(None)


def enabled() -> bool:
    """Whether paid calls may be made: AI_ENABLED, then the AI credit page.

    The page starts switched off, so saving a key never spends anything.
    """
    return env.get_bool("AI_ENABLED", True) and (_ledger is None or credit.allowed(_ledger))


def has_key() -> bool:
    return any(env.get(key) for key in _KEY_FOR.values())


def is_available(name: str) -> bool:
    if not enabled() or not env.get(_KEY_FOR[name]):
        return False
    if _ledger is not None and model_for(name) not in credit.PRICES:
        return False
    since = _unusable.get(name, 0.0)
    if not since:
        return True
    if time.time() - since > _UNUSABLE_FOR_SECONDS:
        _unusable.pop(name, None)
        log.info(f"retrying {name} after an earlier refusal")
        return True
    return False


def mark_unusable_if_permanent(name: str, error: Exception) -> bool:
    text = str(error).lower()
    if any(marker in text for marker in _UNUSABLE_MARKERS):
        _unusable[name] = time.time()
        return True
    return False


def preferred() -> str:
    """The service that has a key and would be used first, on or off."""
    choice = (env.get("WRITER", "auto") or "auto").strip().lower()
    names = (choice,) if choice in PROVIDERS else PROVIDERS
    keyed = [name for name in names if env.get(_KEY_FOR[name])]
    return next((name for name in keyed if model_for(name) in credit.PRICES), next(iter(keyed), ""))


def active(prefer: str | None = None) -> str:
    """The service that would answer now, or an empty string for none."""
    choice = (prefer or env.get("WRITER", "auto") or "auto").strip().lower()
    if choice == "template":
        return ""
    if choice in PROVIDERS:
        return choice if is_available(choice) else ""
    return next((name for name in PROVIDERS if is_available(name)), "")


def model_for(name: str) -> str:
    if name == "openai":
        return env.get("OPENAI_MODEL", OPENAI_DEFAULT_MODEL) or OPENAI_DEFAULT_MODEL
    return env.get("ANTHROPIC_MODEL", ANTHROPIC_DEFAULT_MODEL) or ANTHROPIC_DEFAULT_MODEL


# ------------------------------------------------------------------ spending


def _usage_key() -> str:
    return f"ai_calls:{datetime.now(timezone.utc).date().isoformat()}"


def daily_limit() -> int:
    return max(0, env.get_int("AI_DAILY_CALLS", DEFAULT_DAILY_CALLS))


def usage() -> dict[str, int]:
    used = int(_ledger.get_setting(_usage_key(), "0") or 0) if _ledger else 0
    return {"used": used, "limit": daily_limit()}


def _reserve() -> None:
    if _ledger is not None and not _ledger.reserve(_usage_key(), daily_limit()):
        raise Unavailable(
            f"the daily limit of {daily_limit()} AI calls is used up (AI_DAILY_CALLS)"
        )


# --------------------------------------------------------------------- calls


def complete(
    system: str,
    user: str,
    *,
    prefer: str | None = None,
    max_tokens: int = 2000,
    timeout: int = 90,
    retries: int = 2,
) -> Completion:
    """Ask the active service one question. Raises rather than returning half."""
    name = active(prefer)
    if not name:
        raise Unavailable("no AI service is available")
    model = model_for(name)
    tries = max(1, retries)
    # Each try is paid for on its own. One that timed out may still be on the
    # bill, and a second one that works must not wipe that out.
    for attempt in range(1, tries + 1):
        try:
            data = _paid_call(name, model, system, user, max_tokens, timeout)
            break
        except Unavailable:
            raise
        except Exception as exc:  # noqa: BLE001 - noted here, handled by the caller
            if mark_unusable_if_permanent(name, exc) or attempt == tries or not _worth_retrying(exc):
                raise
            time.sleep(1.5**attempt)
    text = _openai_text(data) if name == "openai" else _anthropic_text(data)
    return Completion(text=text.strip(), tokens=sum(_tokens(data)), label=f"{name}:{model}")


def _worth_retrying(exc: Exception) -> bool:
    if isinstance(exc, http.HttpError):
        return exc.status in http.RETRY_STATUS
    return isinstance(exc, OSError)     # includes timeouts and lost connections


def _paid_call(
    name: str, model: str, system: str, user: str, max_tokens: int, timeout: int
) -> dict[str, Any]:
    """One request, with the most it could cost set aside until the bill is known."""
    _reserve()
    call = _openai if name == "openai" else _anthropic
    if _ledger is None:
        return call(system, user, max_tokens, timeout)
    ceiling = max_tokens + (REASONING_HEADROOM if name == "openai" else 0)
    taken = credit.most_it_could_cost(model, system + user, ceiling)
    entry = credit.take(_ledger, taken)
    if not entry:
        raise Unavailable("the AI credit set aside for JobSeeker is used up")
    try:
        data = call(system, user, max_tokens, timeout)
    except http.HttpError as exc:
        # Turned away at the door costs nothing. A server that broke half way, or
        # silence, may have done the work first, so those stay counted.
        if 400 <= exc.status < 500 and exc.status != 408:
            credit.settle(_ledger, entry, taken, 0)
        raise
    read, written = _tokens(data)
    if read + written:
        credit.settle(_ledger, entry, taken, credit.cost(model, read, written))
    return data


def _tokens(data: dict[str, Any]) -> tuple[int, int]:
    used = data.get("usage") or {}
    return int(used.get("input_tokens", 0)), int(used.get("output_tokens", 0))


def _openai(
    system: str, user: str, max_tokens: int, timeout: int
) -> dict[str, Any]:
    return http.post_json(
        OPENAI_URL,
        json_body={
            "model": model_for("openai"),
            "instructions": system,
            "input": user,
            "max_output_tokens": max_tokens + REASONING_HEADROOM,
            "reasoning": {"effort": env.get("OPENAI_REASONING", "low") or "low"},
            # Applications hold personal details, so ask for nothing to be kept.
            "store": False,
        },
        headers={"Authorization": f"Bearer {env.require('OPENAI_API_KEY')}"},
        timeout=timeout,
        retries=1,      # `complete` does it, so every try is counted
    )


def _openai_text(data: dict[str, Any]) -> str:
    if data.get("status") != "completed":
        reason = (data.get("incomplete_details") or data.get("error") or {})
        raise RuntimeError(f"OpenAI did not finish the reply: {reason}")
    text = "".join(
        part.get("text", "")
        for item in data.get("output") or []
        if item.get("type") == "message"
        for part in item.get("content") or []
        if part.get("type") == "output_text"
    )
    if not text.strip():
        raise RuntimeError("OpenAI returned an empty reply")
    return text


def _anthropic(
    system: str, user: str, max_tokens: int, timeout: int
) -> dict[str, Any]:
    return http.post_json(
        ANTHROPIC_URL,
        json_body={
            "model": model_for("claude"),
            "max_tokens": max_tokens,
            "system": system,
            "messages": [{"role": "user", "content": user}],
        },
        headers={
            "x-api-key": env.require("ANTHROPIC_API_KEY"),
            "anthropic-version": ANTHROPIC_VERSION,
        },
        timeout=timeout,
        retries=1,      # `complete` does it, so every try is counted
    )


def _anthropic_text(data: dict[str, Any]) -> str:
    return "".join(
        b.get("text", "") for b in data.get("content") or [] if b.get("type") == "text"
    )
