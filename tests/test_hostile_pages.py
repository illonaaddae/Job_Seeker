"""Scraped pages come from sites nobody vetted, so parsing them must stay fast
and every body must be capped before it is decoded."""

import gzip
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import unittest
from unittest import mock

from jobseeker.enrich import careers
from jobseeker.sources.manual import _guess_company, _guess_title
from jobseeker.util import http
from jobseeker.util.text import strip_html


class _FakeResponse:
    def __init__(
        self, body: bytes, headers: dict[str, str] | None = None, length: int | None = None
    ) -> None:
        self._body = body
        self.status = 200
        self.headers = headers or {}
        self.length = length

    def read(self, amount: int = -1) -> bytes:
        return self._body if amount < 0 else self._body[:amount]

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


class TestBodyLimits(unittest.TestCase):
    def _request(self, body: bytes, headers: dict[str, str] | None = None, length=None, **kwargs):
        fake = _FakeResponse(body, headers, length)
        with mock.patch.object(http._OPENER, "open", return_value=fake):
            return http.request("GET", "https://example.com", retries=1, **kwargs)

    def test_body_cut_short_is_refused(self):
        with self.assertRaises(http.IncompleteRead):
            self._request(b"partial", length=100)

    def test_oversized_body_is_refused(self):
        with self.assertRaises(http.ResponseTooLarge):
            self._request(b"a" * 101, max_bytes=100)

    def test_gzip_bomb_is_refused_without_inflating(self):
        bomb = gzip.compress(b"\0" * (50 * 1024 * 1024))
        with self.assertRaises(http.ResponseTooLarge):
            self._request(bomb, {"Content-Encoding": "gzip"})

    def test_small_gzip_body_is_decoded(self):
        response = self._request(gzip.compress(b"hello"), {"Content-Encoding": "gzip"})
        self.assertEqual(response.text, "hello")

    def test_multi_member_gzip_is_fully_decoded(self):
        body = gzip.compress(b"hello ") + gzip.compress(b"world")
        response = self._request(body, {"Content-Encoding": "gzip"})
        self.assertEqual(response.text, "hello world")

    def test_flood_of_gzip_members_is_refused_quickly(self):
        body = gzip.compress(b"") * 90000
        started = time.perf_counter()
        with self.assertRaises(http.ResponseTooLarge):
            self._request(body, {"Content-Encoding": "gzip"})
        self.assertLess(time.perf_counter() - started, 1.0)

    def test_truncated_gzip_is_refused(self):
        with self.assertRaises(EOFError):
            self._request(gzip.compress(b"hello" * 1000)[:-12], {"Content-Encoding": "gzip"})

    def test_redirect_body_is_not_drained_in_full(self):
        sent = {"bytes": 0}

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path == "/ok":
                    self.send_response(200)
                    self.send_header("Content-Length", "2")
                    self.end_headers()
                    self.wfile.write(b"ok")
                    return
                self.send_response(302)
                self.send_header("Location", "/ok")
                self.send_header("Connection", "close")
                self.end_headers()
                chunk = b"x" * 65536
                try:
                    while sent["bytes"] < 64 * 1024 * 1024:
                        self.wfile.write(chunk)
                        sent["bytes"] += len(chunk)
                except OSError:
                    pass

            def log_message(self, *_):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            url = f"http://127.0.0.1:{server.server_address[1]}/start"
            self.assertEqual(http.request("GET", url, retries=1).text, "ok")
        finally:
            server.shutdown()
            server.server_close()
        self.assertLess(sent["bytes"], 16 * 1024 * 1024)


class TestLinearParsing(unittest.TestCase):
    def assertFast(self, func, *args, limit: float = 1.0):
        started = time.perf_counter()
        func(*args)
        self.assertLess(time.perf_counter() - started, limit)

    def test_unclosed_script_tags(self):
        self.assertFast(strip_html, "<script>" * 200000)

    def test_unclosed_angle_brackets(self):
        self.assertFast(strip_html, "<" * 500000)
        self.assertFast(strip_html, "<li" * 200000)

    def test_unclosed_meta_and_title_tags(self):
        page = '<meta property="og:title" ' * 80000 + "<title>" * 80000
        self.assertFast(_guess_title, page)
        self.assertFast(_guess_company, page, "https://acme.com")

    def test_long_run_without_at_sign(self):
        page = "a" * (5 * 1024 * 1024)
        with mock.patch.object(careers.http, "get_text", return_value=page):
            self.assertFast(careers.harvest_emails, "acme.com", limit=2.0)

    def test_script_and_style_are_still_removed(self):
        text = strip_html("<p>Keep</p><script type='x'>drop()</script ><style>.a{}</style>me")
        self.assertEqual(text, "Keep\nme")

    def test_unclosed_script_example_keeps_the_rest(self):
        text = strip_html("R&amp;D role. Know &lt;script&gt; tags. Must have Python.")
        self.assertEqual(text, "R&D role. Know tags. Must have Python.")

    def test_og_tags_are_still_read(self):
        page = (
            '<meta property="og:title" content="Backend Engineer at Acme | Board">'
            '<meta property="og:site_name" content="Acme">'
        )
        self.assertEqual(_guess_title(page), "Backend Engineer")
        self.assertEqual(_guess_company(page, "https://x.com"), "Acme")

    def test_emails_are_still_harvested(self):
        page = '<a href="mailto:careers@acme.com">x</a> or jobs@acme.com.'
        with mock.patch.object(careers.http, "get_text", return_value=page):
            emails = dict(careers.harvest_emails("acme.com", max_pages=1))
        self.assertIn("careers@acme.com", emails)
        self.assertIn("jobs@acme.com", emails)


if __name__ == "__main__":
    unittest.main()
