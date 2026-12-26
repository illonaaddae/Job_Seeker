"""The application forms this may open, and nothing else.

An allow list rather than a block list. A job posting is a web page nobody
vetted, so its link must not be able to send a browser holding someone's CV and
phone number to an arbitrary address.
"""

from __future__ import annotations

import re
from urllib.parse import parse_qs, urlsplit

HOSTS = {
    "greenhouse": (
        "job-boards.greenhouse.io", "boards.greenhouse.io",
        "job-boards.eu.greenhouse.io", "boards.eu.greenhouse.io",
    ),
    "lever": ("jobs.lever.co", "jobs.eu.lever.co"),
    "ashby": ("jobs.ashbyhq.com",),
}

LABELS = {"greenhouse": "Greenhouse", "lever": "Lever", "ashby": "Ashby"}

_LEVER_PATH = re.compile(r"^/[\w.%-]+/[0-9a-fA-F-]{36}(?:/apply)?/?$")
_ASHBY_PATH = re.compile(r"^/[\w.%-]+/[0-9a-fA-F-]{36}(?:/application)?/?$")
_GREENHOUSE_PATH = re.compile(r"^/([\w-]+)/jobs/(\d+)/?$")


def provider_for(url: str) -> str:
    """The form provider behind a link, or an empty string."""
    try:
        parts = urlsplit(url or "")
        port = parts.port
    except ValueError:
        return ""
    if parts.scheme != "https" or port not in (None, 443) or parts.username or parts.password:
        return ""
    host = (parts.hostname or "").lower()
    return next((name for name, hosts in HOSTS.items() if host in hosts), "")


def is_allowed(url: str) -> bool:
    return bool(provider_for(url))


def greenhouse_form(board: str, job_id: str) -> str:
    """Greenhouse's plain form.

    Many companies wrap Greenhouse in their own careers site. This address
    always serves the bare form, whichever site the posting links to.
    """
    if not re.fullmatch(r"[\w-]+", board or "") or not re.fullmatch(r"\d+", str(job_id)):
        return ""
    return f"https://job-boards.greenhouse.io/embed/job_app?for={board}&token={job_id}"


def form_url(url: str) -> str:
    """Turn a posting link into the address of its form, or empty if unknown."""
    provider = provider_for(url)
    if not provider:
        return ""
    parts = urlsplit(url)
    base = f"https://{parts.hostname}{parts.path.rstrip('/')}"
    if provider == "lever" and _LEVER_PATH.match(parts.path):
        return base if base.endswith("/apply") else f"{base}/apply"
    if provider == "ashby" and _ASHBY_PATH.match(parts.path):
        return base if base.endswith("/application") else f"{base}/application"
    if provider == "greenhouse":
        match = _GREENHOUSE_PATH.match(parts.path)
        if match:
            return base
        query = parse_qs(parts.query)
        if parts.path.rstrip("/") == "/embed/job_app":
            board, token = query.get("for", [""])[0], query.get("token", [""])[0]
            made = greenhouse_form(board, token)
            return made.replace("job-boards.greenhouse.io", parts.hostname or "") if made else ""
    return ""
