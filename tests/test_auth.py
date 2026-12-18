"""Authentication is the only thing standing between the internet and an inbox."""

import http.client
import json
import os
import tempfile
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from jobseeker.config import Settings
from jobseeker.pipeline import Pipeline
from jobseeker.server.app import build_handler
from jobseeker.server.auth import (
    LoginThrottle,
    SessionSigner,
    hash_password,
    token_matches,
    verify_password,
)


class TestPasswordHashing(unittest.TestCase):
    def test_the_plain_password_never_appears_in_the_hash(self):
        encoded = hash_password("correct horse battery staple")
        self.assertNotIn("correct", encoded)
        self.assertTrue(encoded.startswith("scrypt$"))

    def test_the_right_password_verifies(self):
        encoded = hash_password("a-good-password")
        self.assertTrue(verify_password("a-good-password", encoded))

    def test_a_wrong_password_is_rejected(self):
        encoded = hash_password("a-good-password")
        self.assertFalse(verify_password("a-good-passworE", encoded))
        self.assertFalse(verify_password("", encoded))

    def test_the_same_password_hashes_differently_each_time(self):
        # A per password salt means two identical passwords are not detectable
        # as identical from the stored hashes.
        self.assertNotEqual(hash_password("same"), hash_password("same"))

    def test_a_corrupt_hash_fails_closed(self):
        for broken in ("", "garbage", "scrypt$bad", "bcrypt$1$2$3$4$5"):
            with self.subTest(hash=broken):
                self.assertFalse(verify_password("anything", broken))


class TestSessions(unittest.TestCase):
    def setUp(self):
        self.signer = SessionSigner("a-signing-secret")

    def test_a_freshly_issued_token_verifies(self):
        self.assertIsNotNone(self.signer.verify(self.signer.issue()))

    def test_a_tampered_payload_is_rejected(self):
        token = self.signer.issue()
        body, _, signature = token.partition(".")
        forged = f"{body[:-2]}xx.{signature}"
        self.assertIsNone(self.signer.verify(forged))

    def test_a_token_from_another_secret_is_rejected(self):
        other = SessionSigner("a-different-secret")
        self.assertIsNone(self.signer.verify(other.issue()))

    def test_an_expired_token_is_rejected(self):
        self.assertIsNone(self.signer.verify(self.signer.issue(hours=0)))

    def test_rubbish_is_rejected_rather_than_raising(self):
        for value in ("", "no-dot", "a.b", "....", "x" * 500):
            with self.subTest(token=value):
                self.assertIsNone(self.signer.verify(value))


class TestThrottle(unittest.TestCase):
    def test_lockout_after_repeated_failures(self):
        throttle = LoginThrottle(max_attempts=3, window=60, lockout=60)
        self.assertEqual(throttle.locked_for("1.2.3.4"), 0)
        for _ in range(3):
            throttle.record_failure("1.2.3.4")
        self.assertGreater(throttle.locked_for("1.2.3.4"), 0)

    def test_a_success_clears_the_count(self):
        throttle = LoginThrottle(max_attempts=3)
        throttle.record_failure("1.2.3.4")
        throttle.record_success("1.2.3.4")
        self.assertEqual(throttle.locked_for("1.2.3.4"), 0)

    def test_clients_are_throttled_independently(self):
        throttle = LoginThrottle(max_attempts=2, lockout=60)
        throttle.record_failure("1.1.1.1")
        throttle.record_failure("1.1.1.1")
        self.assertGreater(throttle.locked_for("1.1.1.1"), 0)
        self.assertEqual(throttle.locked_for("2.2.2.2"), 0)

    def test_old_failures_fall_out_of_the_window(self):
        throttle = LoginThrottle(max_attempts=3, window=1, lockout=60)
        throttle.record_failure("1.2.3.4")
        throttle.record_failure("1.2.3.4")
        time.sleep(1.1)
        # The two stale failures are discarded, so this is treated as the first.
        self.assertEqual(throttle.record_failure("1.2.3.4"), 2)


    def test_failures_across_many_clients_trip_the_global_lockout(self):
        throttle = LoginThrottle(max_attempts=8, global_max_attempts=5, global_lockout=60)
        for n in range(5):
            throttle.record_failure(f"10.0.0.{n}")
        self.assertGreater(throttle.locked_for("10.0.0.99"), 0)

    def test_the_global_lockout_grows_on_each_repeat(self):
        throttle = LoginThrottle(global_max_attempts=2, global_lockout=10, lockout=900)
        throttle.record_failure("a")
        throttle.record_failure("b")
        first = throttle.locked_for("c")
        throttle.record_failure("c")
        throttle.record_failure("d")
        self.assertGreater(throttle.locked_for("e"), first)


class TestLoginEndpointThrottle(unittest.TestCase):
    """The lockout must hold however the caller fills in X-Forwarded-For."""

    PASSWORD = "the-real-password"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        pipeline = Pipeline(
            Settings(
                profile_path="data/profile.example.json",
                boards_path="data/boards.json",
                db_path=str(root / "test.db"),
                letters_dir=str(root / "letters"),
                cv_dir=str(root / "cv"),
                writer="template",
            )
        )
        pipeline.db.set_setting("auth_password_hash", hash_password(self.PASSWORD))
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), build_handler(pipeline))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.tmp.cleanup()

    def _login(self, password: str, forwarded: str | None = None) -> int:
        conn = http.client.HTTPConnection(*self.server.server_address, timeout=10)
        headers = {"Content-Type": "application/json"}
        if forwarded is not None:
            headers["X-Forwarded-For"] = forwarded
        conn.request("POST", "/auth/login", json.dumps({"password": password}), headers)
        status = conn.getresponse().status
        conn.close()
        return status

    def test_rotating_the_first_forwarded_entry_does_not_avoid_the_lockout(self):
        # The proxy appends the real address; the attacker controls the rest.
        statuses = [
            self._login("wrong-password", f"198.51.100.{n}, 203.0.113.7") for n in range(9)
        ]
        self.assertEqual(statuses[:8], [401] * 8)
        self.assertEqual(statuses[8], 429)
        self.assertEqual(self._login(self.PASSWORD, "192.0.2.1, 203.0.113.7"), 429)

    def test_the_header_is_ignored_without_a_trusted_proxy(self):
        with mock.patch.dict(os.environ, {"TRUSTED_PROXY_HOPS": "0"}):
            statuses = [self._login("wrong-password", f"198.51.100.{n}") for n in range(9)]
        self.assertEqual(statuses[8], 429)

    def test_a_forwarded_port_does_not_make_a_new_client(self):
        statuses = [
            self._login("wrong-password", f"203.0.113.7:{40000 + n}") for n in range(9)
        ]
        self.assertEqual(statuses[8], 429)

    def test_the_right_password_still_signs_in(self):
        self.assertEqual(self._login(self.PASSWORD, "203.0.113.7"), 200)


class TestApiTokens(unittest.TestCase):
    def test_matching_and_mismatching_tokens(self):
        self.assertTrue(token_matches("abc123", "abc123"))
        self.assertFalse(token_matches("abc124", "abc123"))
        self.assertFalse(token_matches("", ""))
        self.assertFalse(token_matches("anything", ""))


if __name__ == "__main__":
    unittest.main()
