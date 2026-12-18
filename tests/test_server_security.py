"""The local API must not be drivable or readable by other websites."""

import http.client
import json
import threading
import unittest
from http.server import ThreadingHTTPServer

from jobseeker.server.app import Handler, LoginThrottle


class _StubApi:
    def __init__(self):
        self.calls = []
        self.password_set = []

    def password_hash(self):
        return ""

    def password_source(self):
        return "none", ""

    def dispatch(self, method, path, query, body):
        self.calls.append((method, path))
        return {"ok": True}

    def set_password_hash(self, encoded):
        self.password_set.append(encoded)

    def signer(self):
        raise AssertionError("no session should be issued in these tests")


class TestLocalRequestOrigin(unittest.TestCase):
    def setUp(self):
        self.api = _StubApi()
        handler = type(
            "TestHandler",
            (Handler,),
            {
                "api": self.api,
                "token": "",
                "dist": None,
                "throttle": LoginThrottle(),
                "brand": "test",
                "allowed_hosts": frozenset({"jobs.example.com"}),
                "enforce_host": True,
                "log_message": lambda *a: None,
            },
        )
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def request(self, method, path, headers=None, body=None):
        headers = {"Host": f"127.0.0.1:{self.port}", **(headers or {})}
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.request(method, path, body=body, headers=headers)
        response = conn.getresponse()
        response.read()
        conn.close()
        return response.status

    def post(self, path, headers=None, body="{}"):
        return self.request(
            "POST", path, {"Content-Type": "application/json", **(headers or {})}, body
        )

    def test_a_same_origin_json_post_is_accepted(self):
        status = self.post(
            "/api/run/discover", {"Origin": f"http://127.0.0.1:{self.port}"}
        )
        self.assertEqual(status, 200)
        self.assertEqual(self.api.calls, [("POST", "/api/run/discover")])

    def test_a_post_without_origin_is_accepted_for_scripts(self):
        self.assertEqual(self.post("/api/run/discover"), 200)

    def test_a_simple_content_type_smuggling_json_is_refused(self):
        for content_type in (
            "text/plain; x=application/json",
            "text/plain;application/json",
            "application/x-www-form-urlencoded; a=application/json",
            "multipart/form-data; boundary=application/json",
        ):
            with self.subTest(content_type=content_type):
                status = self.post("/api/run/discover", {"Content-Type": content_type})
                self.assertEqual(status, 400)
        self.assertEqual(self.api.calls, [])

    def test_a_json_content_type_with_parameters_is_accepted(self):
        status = self.post(
            "/api/run/discover", {"Content-Type": "application/json; charset=utf-8"}
        )
        self.assertEqual(status, 200)

    def test_a_foreign_origin_is_refused(self):
        for origin in ("https://evil.example", "null", f"http://localhost:{self.port + 1}"):
            with self.subTest(origin=origin):
                status = self.post("/api/run/discover", {"Origin": origin})
                self.assertEqual(status, 403)
        self.assertEqual(self.api.calls, [])

    def test_a_foreign_origin_cannot_set_the_first_password(self):
        status = self.post(
            "/auth/password",
            {"Origin": "https://evil.example"},
            json.dumps({"new_password": "attacker-chosen-password"}),
        )
        self.assertEqual(status, 403)
        self.assertEqual(self.api.password_set, [])

    def test_a_rebound_host_is_refused_for_reads_and_writes(self):
        rebound = f"evil.example:{self.port}"
        self.assertEqual(self.request("GET", "/api/profile", {"Host": rebound}), 421)
        status = self.post(
            "/api/run/discover", {"Host": rebound, "Origin": f"http://{rebound}"}
        )
        self.assertEqual(status, 421)
        self.assertEqual(self.api.calls, [])

    def test_loopback_on_another_port_is_refused(self):
        host = f"localhost:{self.port + 1}"
        self.assertEqual(self.request("GET", "/api/profile", {"Host": host}), 421)

    def test_known_hosts_are_accepted(self):
        for host in (f"localhost:{self.port}", f"127.0.0.1:{self.port}", "jobs.example.com"):
            with self.subTest(host=host):
                self.assertEqual(self.request("GET", "/api/profile", {"Host": host}), 200)

    def test_a_missing_or_malformed_host_is_refused(self):
        for host in ("", "a b", "evil.example/@127.0.0.1"):
            with self.subTest(host=host):
                self.assertEqual(self.request("GET", "/api/profile", {"Host": host}), 421)


if __name__ == "__main__":
    unittest.main()
