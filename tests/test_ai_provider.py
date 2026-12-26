"""Which AI service writes, what it is sent, and the limits on what it costs."""

import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from jobseeker.db import Database
from jobseeker.llm import credit, get_writer, provider
from jobseeker.models import Job
from jobseeker.persona import Persona
from jobseeker.util.http import HttpError

KEYS = (
    "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "WRITER", "AI_ENABLED",
    "AI_DAILY_CALLS", "OPENAI_MODEL",
)


def openai_reply(text: str) -> dict:
    return {
        "status": "completed",
        "output": [
            {"type": "reasoning", "summary": []},
            {"type": "message", "content": [{"type": "output_text", "text": text}]},
        ],
        "usage": {"input_tokens": 100, "output_tokens": 20},
    }


class ProviderTestCase(unittest.TestCase):
    def setUp(self):
        self.env = mock.patch.dict(os.environ, {}, clear=False)
        self.env.start()
        for key in KEYS:
            os.environ.pop(key, None)
        provider.reset()
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.tmp.name) / "t.db")

    def tearDown(self):
        provider.reset()
        self.env.stop()
        self.tmp.cleanup()


class TestChoice(ProviderTestCase):
    def test_openai_is_used_when_both_keys_are_set(self):
        os.environ.update(OPENAI_API_KEY="k", ANTHROPIC_API_KEY="k")
        self.assertEqual(provider.active(), "openai")
        self.assertEqual(get_writer("auto").name, "openai")

    def test_claude_still_works_on_its_own(self):
        os.environ["ANTHROPIC_API_KEY"] = "k"
        self.assertEqual(provider.active(), "claude")

    def test_no_key_means_templates(self):
        self.assertEqual(provider.active(), "")
        self.assertEqual(get_writer("auto").name, "template")

    def test_the_off_switch_wins(self):
        os.environ.update(OPENAI_API_KEY="k", AI_ENABLED="false")
        self.assertEqual(provider.active(), "")
        with self.assertRaises(provider.Unavailable):
            provider.complete("s", "u")

    def test_a_refused_key_hands_over_to_the_other_service(self):
        os.environ.update(OPENAI_API_KEY="k", ANTHROPIC_API_KEY="k")
        with mock.patch(
            "jobseeker.util.http.post_json",
            side_effect=RuntimeError("HTTP 429: insufficient_quota"),
        ):
            with self.assertRaises(RuntimeError):
                provider.complete("s", "u")
        self.assertEqual(provider.active(), "claude")


class TestOpenAIRequest(ProviderTestCase):
    def test_the_request_and_the_reply(self):
        os.environ["OPENAI_API_KEY"] = "secret-key"
        with mock.patch(
            "jobseeker.util.http.post_json", return_value=openai_reply("Hello")
        ) as post:
            result = provider.complete("rules", "question", max_tokens=700)
        self.assertEqual(post.call_args.args[0], "https://api.openai.com/v1/responses")
        body = post.call_args.kwargs["json_body"]
        self.assertEqual(body["instructions"], "rules")
        self.assertEqual(body["input"], "question")
        self.assertIs(body["store"], False)
        self.assertGreaterEqual(body["max_output_tokens"], 700)
        self.assertEqual(
            post.call_args.kwargs["headers"]["Authorization"], "Bearer secret-key"
        )
        self.assertEqual((result.text, result.tokens), ("Hello", 120))
        self.assertTrue(result.label.startswith("openai:"))

    def test_a_cut_off_reply_is_an_error_not_half_a_letter(self):
        os.environ["OPENAI_API_KEY"] = "k"
        reply = openai_reply("Half a sen") | {"status": "incomplete"}
        with mock.patch("jobseeker.util.http.post_json", return_value=reply):
            with self.assertRaises(RuntimeError):
                provider.complete("s", "u")

    def test_a_failed_call_falls_back_to_the_template(self):
        os.environ["OPENAI_API_KEY"] = "k"
        job = Job(title="Frontend Engineer", company_name="Acme", source="t",
                  external_id="1", description="React and TypeScript. " * 30)
        with mock.patch("jobseeker.util.http.post_json", side_effect=RuntimeError("boom")):
            draft = get_writer("auto").write(Persona.load("data/profile.example.json"), job)
        self.assertIn("template", draft.generator)
        self.assertIn("Acme", draft.email_body)


class TestDailyLimit(ProviderTestCase):
    def test_parallel_calls_cannot_pass_the_limit(self):
        os.environ.update(OPENAI_API_KEY="k", AI_DAILY_CALLS="5")
        provider.set_ledger(self.db)
        credit.save(self.db, {"left": 20, "keep": 0, "on": True}, has_key=True)
        done, refused = [], []

        def call():
            try:
                done.append(provider.complete("s", "u"))
            except provider.Unavailable:
                refused.append(1)

        with mock.patch("jobseeker.util.http.post_json", return_value=openai_reply("ok")):
            threads = [threading.Thread(target=call) for _ in range(20)]
            [t.start() for t in threads]
            [t.join() for t in threads]
        self.assertEqual((len(done), len(refused)), (5, 15))
        self.assertEqual(provider.usage()["used"], 5)


class TestCredit(ProviderTestCase):
    def setUp(self):
        super().setUp()
        os.environ.update(OPENAI_API_KEY="k", OPENAI_MODEL="gpt-6.1-terra")
        provider.set_ledger(self.db)
        self.post = mock.patch("jobseeker.util.http.post_json", return_value=openai_reply("ok")).start()
        self.addCleanup(mock.patch.stopall)

    def fill(self, left=5.0, keep=1.0):
        credit.save(self.db, {"left": left, "keep": keep, "on": True}, has_key=True)

    def test_a_new_key_spends_nothing_until_it_is_switched_on(self):
        self.assertEqual(provider.active(), "")
        with self.assertRaises(provider.Unavailable):
            provider.complete("s", "u")
        self.post.assert_not_called()

    def test_the_older_claude_key_is_held_back_too(self):
        os.environ.pop("OPENAI_API_KEY")
        os.environ["ANTHROPIC_API_KEY"] = "k"
        self.assertEqual(provider.active(), "")

    def test_a_call_costs_what_it_used(self):
        self.fill()
        provider.complete("s", "u")
        now = credit.report(self.db)
        # 100 read at $1.25 and 20 written at $5 per million.
        self.assertAlmostEqual(now["spent_today"], 0.000225)
        self.assertAlmostEqual(now["left"], 5 - 0.000225)
        self.assertAlmostEqual(now["spent_month"], now["spent_today"])

    def test_it_stops_before_the_amount_to_keep(self):
        self.fill(left=1.0001)
        with self.assertRaises(provider.Unavailable):
            provider.complete("s", "u")
        self.post.assert_not_called()
        self.assertAlmostEqual(credit.report(self.db)["left"], 1.0001)

    def test_parallel_calls_never_go_below_it(self):
        self.fill(left=1.2)
        self.post.return_value = openai_reply("ok") | {"usage": {"input_tokens": 101, "output_tokens": 4000}}

        def call():
            for _ in range(5):
                try:
                    provider.complete("s", "u")
                except provider.Unavailable:
                    return

        threads = [threading.Thread(target=call) for _ in range(10)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertGreater(self.post.call_count, 0)
        self.assertLess(self.post.call_count, 50)
        self.assertGreaterEqual(credit.report(self.db)["left"], 1.0)

    def test_two_calls_that_look_at_the_same_moment_cannot_both_spend(self):
        self.fill(left=1.5)
        both_looked, taken = threading.Barrier(2), []
        load = credit._load

        def slow_load(db):
            state = load(db)
            try:
                both_looked.wait(timeout=0.3)
            except threading.BrokenBarrierError:
                pass    # as it should be: the second one was made to wait
            return state

        with mock.patch.object(credit, "_load", slow_load):
            threads = [
                threading.Thread(target=lambda: taken.append(bool(credit.take(self.db, 400_000))))
                for _ in range(2)
            ]
            [t.start() for t in threads]
            [t.join() for t in threads]
        self.assertEqual(sorted(taken), [False, True])

    def test_a_try_that_was_lost_stays_counted_when_the_next_one_works(self):
        for second in (openai_reply("ok"), HttpError(400, "u", "x")):
            with self.subTest(second), mock.patch.object(provider.time, "sleep"):
                self.post.reset_mock()
                self.fill()
                self.post.side_effect = [TimeoutError(), second]
                try:
                    provider.complete("s", "u")
                except HttpError:
                    pass
                lost = credit.most_it_could_cost("gpt-6.1-terra", "su", 4000) / 1e6
                self.assertEqual(self.post.call_count, 2)
                self.assertEqual({c.kwargs["retries"] for c in self.post.call_args_list}, {1})
                self.assertLessEqual(credit.report(self.db)["left"], 5 - lost + 1e-9)

    def test_a_reply_without_a_bill_stays_counted(self):
        self.fill()
        self.post.return_value = {k: v for k, v in openai_reply("ok").items() if k != "usage"}
        provider.complete("s", "u")
        self.assertLess(credit.report(self.db)["left"], 4.99)

    def test_a_balance_typed_in_during_a_call_is_not_added_to(self):
        self.fill()

        def top_up(*_, **__):
            credit.save(self.db, {"left": 2.0}, has_key=True)
            return openai_reply("ok")

        self.post.side_effect = top_up
        provider.complete("s", "u")
        self.assertAlmostEqual(credit.report(self.db)["left"], 2 - 0.000225)

    def test_a_refusal_is_free_and_silence_is_not(self):
        mock.patch.object(provider.time, "sleep").start()
        for error, free in (
            (HttpError(400, "u", "x"), True), (HttpError(429, "u", "x"), True),
            (HttpError(500, "u", "x"), False), (TimeoutError(), False),
        ):
            with self.subTest(error):
                self.fill()
                self.post.side_effect = error
                with self.assertRaises(type(error)):
                    provider.complete("s", "u")
                self.assertEqual(credit.report(self.db)["left"] == 5.0, free)

    def test_a_reply_that_was_cut_off_is_still_paid_for(self):
        self.fill()
        self.post.return_value = openai_reply("Half") | {"status": "incomplete"}
        with self.assertRaises(RuntimeError):
            provider.complete("s", "u")
        self.assertAlmostEqual(credit.report(self.db)["spent_today"], 0.000225)

    def test_what_is_entered_is_checked(self):
        for bad in (
            {"left": -1}, {"left": "5"}, {"left": 5000}, {"left": True}, {"left": float("nan")},
            {"on": "yes"}, {"on": True}, {"spent": 0},
        ):
            with self.subTest(bad), self.assertRaises(ValueError):
                credit.save(self.db, bad, has_key=True)
        with self.assertRaises(ValueError):
            credit.save(self.db, {"left": 5, "on": True}, has_key=False)
        self.assertEqual(credit.report(self.db)["left"], 0)

    def test_a_model_without_a_known_price_is_never_called(self):
        self.fill()
        os.environ["OPENAI_MODEL"] = "new-model"
        with self.assertRaises(provider.Unavailable):
            provider.complete("s", "u")
        self.post.assert_not_called()

    def test_the_models_we_ship_with_have_a_price(self):
        for model in (provider.OPENAI_DEFAULT_MODEL, provider.ANTHROPIC_DEFAULT_MODEL):
            self.assertIn(model, credit.PRICES)


if __name__ == "__main__":
    unittest.main()
