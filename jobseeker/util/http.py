"""Tiny HTTP client over urllib with retries, timeouts and JSON helpers.

Exists so the whole engine stays dependency-free (`requests` not required).
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from dataclasses import dataclass
from http.client import IncompleteRead
from typing import Any

DEFAULT_TIMEOUT = 30
DEFAULT_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0 Safari/537.36 JobSeeker/2.0"
)
RETRY_STATUS = {429, 500, 502, 503, 504}

# Scraped pages come from sites nobody vetted, so a body (compressed or not) is
# capped before anything decodes or regex-scans it. API JSON gets more room
# because some boards return every posting with its full description.
MAX_BODY_BYTES = 2 * 1024 * 1024
MAX_JSON_BYTES = 32 * 1024 * 1024
MAX_ERROR_BODY_BYTES = 64 * 1024
# Each gzip member re-copies the input that follows it, so a flood of tiny
# members would be quadratic. Real servers send one.
MAX_GZIP_MEMBERS = 16


class HttpError(RuntimeError):
    def __init__(self, status: int, url: str, body: str) -> None:
        super().__init__(f"HTTP {status} for {url}: {body[:400]}")
        self.status = status
        self.url = url
        self.body = body


class ResponseTooLarge(RuntimeError):
    def __init__(self, url: str, limit: int) -> None:
        super().__init__(f"response from {url} exceeds {limit} bytes")
        self.url = url
        self.limit = limit


def _gunzip(raw: bytes, limit: int) -> bytes | None:
    """Decompress gzip without ever producing more than `limit + 1` bytes.

    Returns None when the output would exceed `limit` or the stream has more
    than MAX_GZIP_MEMBERS members, so a gzip bomb never gets inflated in memory. Handles multi-member streams and raises EOFError
    on a truncated one, as `gzip.decompress` does.
    """
    out = bytearray()
    data = raw
    members = 0
    while data:
        members += 1
        if members > MAX_GZIP_MEMBERS:
            return None
        decompressor = zlib.decompressobj(16 + zlib.MAX_WBITS)
        out += decompressor.decompress(data, limit + 1 - len(out))
        if len(out) > limit or decompressor.unconsumed_tail:
            return None
        if not decompressor.eof:
            raise EOFError("compressed body ended before the end-of-stream marker")
        data = decompressor.unused_data.lstrip(b"\0")
    return bytes(out)


class _BoundedRedirectHandler(urllib.request.HTTPRedirectHandler):
    """urllib drains a redirect's body with an unbounded `read()` before it
    follows the redirect. Cap that drain like any other error body."""

    def http_error_302(self, req, fp, code, msg, headers):  # noqa: ANN001
        drain = fp.read
        fp.read = lambda *_: drain(MAX_ERROR_BODY_BYTES)
        return super().http_error_302(req, fp, code, msg, headers)

    http_error_301 = http_error_303 = http_error_307 = http_error_308 = http_error_302


_OPENER = urllib.request.build_opener(_BoundedRedirectHandler)


@dataclass(slots=True)
class Response:
    status: int
    headers: dict[str, str]
    body: bytes

    @property
    def text(self) -> str:
        return self.body.decode("utf-8", errors="replace")

    def json(self) -> Any:
        return json.loads(self.text or "null")


def request(
    method: str,
    url: str,
    *,
    params: dict[str, Any] | None = None,
    json_body: Any | None = None,
    data: bytes | None = None,
    headers: dict[str, str] | None = None,
    timeout: int = DEFAULT_TIMEOUT,
    retries: int = 3,
    backoff: float = 1.5,
    max_bytes: int = MAX_BODY_BYTES,
) -> Response:
    """Perform an HTTP request, retrying transient failures with backoff.

    Raises ResponseTooLarge when the body, before or after gzip, exceeds
    `max_bytes`.
    """
    if params:
        query = urllib.parse.urlencode(
            {k: v for k, v in params.items() if v is not None}, doseq=True
        )
        url = f"{url}{'&' if '?' in url else '?'}{query}"

    final_headers = {
        "User-Agent": DEFAULT_UA,
        "Accept": "application/json, text/html;q=0.9, */*;q=0.8",
        "Accept-Encoding": "gzip",
    }
    if json_body is not None:
        data = json.dumps(json_body).encode("utf-8")
        final_headers["Content-Type"] = "application/json"
    final_headers.update(headers or {})

    last_error: Exception | None = None
    for attempt in range(retries):
        req = urllib.request.Request(url, data=data, headers=final_headers, method=method.upper())
        try:
            with _OPENER.open(req, timeout=timeout) as resp:
                raw = resp.read(max_bytes + 1)
                if len(raw) > max_bytes:
                    raise ResponseTooLarge(url, max_bytes)
                # A sized read does not raise when the server closes early, so
                # check what is still owed against Content-Length.
                missing = getattr(resp, "length", None)
                if missing:
                    raise IncompleteRead(raw, missing)
                if resp.headers.get("Content-Encoding") == "gzip":
                    inflated = _gunzip(raw, max_bytes)
                    if inflated is None:
                        raise ResponseTooLarge(url, max_bytes)
                    raw = inflated
                return Response(resp.status, dict(resp.headers), raw)
        except urllib.error.HTTPError as exc:
            # Error bodies only feed the exception message, so truncate them.
            body = exc.read(MAX_ERROR_BODY_BYTES)
            try:
                inflated = _gunzip(body, MAX_ERROR_BODY_BYTES)
                if inflated is not None:
                    body = inflated
            except (zlib.error, EOFError):
                pass
            text = body.decode("utf-8", errors="replace")
            if exc.code in RETRY_STATUS and attempt < retries - 1:
                last_error = HttpError(exc.code, url, text)
                time.sleep(backoff ** (attempt + 1))
                continue
            raise HttpError(exc.code, url, text) from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_error = exc
            if attempt < retries - 1:
                time.sleep(backoff ** (attempt + 1))
                continue
            raise
    raise last_error or RuntimeError(f"request to {url} failed")


def get_json(url: str, **kwargs: Any) -> Any:
    kwargs.setdefault("max_bytes", MAX_JSON_BYTES)
    return request("GET", url, **kwargs).json()


def post_json(url: str, **kwargs: Any) -> Any:
    kwargs.setdefault("max_bytes", MAX_JSON_BYTES)
    return request("POST", url, **kwargs).json()


def get_text(url: str, **kwargs: Any) -> str:
    return request("GET", url, **kwargs).text
