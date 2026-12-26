"""The dashboard's endpoints for questions, autopilot and waiting forms."""

import json
import os
import plistlib
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from jobseeker import schedule
from jobseeker.apply.browser import Outcome
from jobseeker.apply.stage import ApplyStage
from jobseeker.models import FormState, Reply
from jobseeker.outreach.mailer import SendResult
from jobseeker.server.app import Api, ApiError
from tests.test_apply_stage import FakeBrowser, StageTestCase, always, ask_visa


class ApiTestCase(StageTestCase):
    def setUp(self):
        super().setUp()
        self.api = Api(self.pipeline)

    def get(self, path):
        return self.api.dispatch("GET", path, {}, {})

    def post(self, path, **body):
        return self.api.dispatch("POST", path, {}, body)

    def refused(self, path, code=400, /, **body):
        with self.assertRaises(ApiError) as caught:
            self.post(path, **body)
        self.assertEqual(caught.exception.status, code)
        return str(caught.exception)


class TestQuestionsApi(ApiTestCase):
    def test_asking_and_answering(self):
        self.add("a")
        self.add("b")
        self.run_with(ask_visa)
        question = self.get("/api/questions")["open"][0]
        self.assertEqual(len(self.get("/api/today")["questions"][0]["for"]), 2)
        self.refused(f"/api/questions/{question['id']}", answer="Perhaps", reuse=True)
        done = self.post(f"/api/questions/{question['id']}", answer="No", reuse=True)
        self.assertEqual(done["released"], 2)
        self.assertEqual(self.get("/api/today")["queued"], 2)
        kept = self.get("/api/questions")["kept"][0]
        self.post("/api/questions/forget", key=kept["key"])
        self.assertEqual(self.get("/api/questions")["kept"], [])


class TestFormActions(ApiTestCase):
    def waiting(self, status):
        app_id = self.add()
        self.run_with(always(status, "why"))
        return app_id

    def test_today_lists_what_needs_a_person(self):
        self.waiting("needs_you")
        row = self.get("/api/today")["forms"][0]
        self.assertEqual((row["form_note"], row["company_name"]), ("why", "acme"))

    def test_an_unclear_one_needs_a_clear_yes_to_retry(self):
        app_id = self.waiting("unclear")
        self.refused(f"/api/applications/{app_id}/form", 409, action="retry")
        self.post(f"/api/applications/{app_id}/form", action="retry", not_received=True)
        self.assertEqual(self.app(app_id).form_state, FormState.READY)

    def test_once_pressed_sending_again_needs_a_clear_yes_whatever_the_page_said(self):
        app_id = self.waiting("needs_you")
        self.pipeline.db.conn.execute("UPDATE applications SET pressed_at='2026-01-01' WHERE id=?", (app_id,))
        self.assertEqual(self.get("/api/today")["forms"][0]["pressed_at"], "2026-01-01")
        for action in ("retry", "finish"):
            self.refused(f"/api/applications/{app_id}/form", 409, action=action)
        self.post(f"/api/applications/{app_id}/form", action="retry", not_received=True)
        self.assertEqual(self.app(app_id).form_state, FormState.READY)

    def test_an_unclear_one_cannot_slip_back_in_the_queue(self):
        app_id = self.waiting("unclear")
        self.refused(f"/api/applications/{app_id}/form", 409, action="finish")
        self.refused(f"/api/applications/{app_id}/status", 409, status="approved")
        self.assertEqual(self.app(app_id).form_state, FormState.UNCLEAR)

    def test_skipping_an_unclear_one_does_not_make_it_new_again(self):
        for path, body in (("form", {"action": "skip"}), ("status", {"status": "withdrawn"})):
            with self.subTest(path):
                app_id = self.add(f"co{path}")
                self.run_with(always("unclear"))
                self.post(f"/api/applications/{app_id}/{path}", **body)
                for status in ("approved", "draft"):
                    self.refused(f"/api/applications/{app_id}/status", 409, status=status)
                # Writing it again, or changing it by any other route, is no way round.
                self.pipeline.draft_one(self.pipeline.db.get_job(self.app(app_id).job_id))
                self.assertEqual(self.app(app_id).status, "withdrawn")
                self.pipeline.db.set_application_status(app_id, "approved", form_state="")
                _, browser, _ = self.run_with(always("submitted"))
                self.assertEqual(browser.submitted, [])

    def test_a_window_closed_without_a_confirmation_is_unclear(self):
        app_id = self.add()
        ApplyStage(self.pipeline, lambda: FakeBrowser(always("unclear"))).finish(app_id)
        self.assertEqual(self.app(app_id).form_state, FormState.UNCLEAR)
        self.assertEqual(self.pipeline.db.used_since("2026-01-01"), 1)
        self.refused(f"/api/applications/{app_id}/form", 409, action="retry")
        self.post(f"/api/applications/{app_id}/form", action="retry", not_received=True)
        self.assertEqual(self.pipeline.db.used_since("2026-01-01"), 0)

    def test_one_being_sent_is_left_alone(self):
        app_id = self.waiting("needs_you")
        self.pipeline.db.set_application_status(app_id, "approved", form_state="submitting")
        for action in ("retry", "skip", "submitted", "finish"):
            self.refused(f"/api/applications/{app_id}/form", 409, action=action, not_received=True)
        self.refused(f"/api/applications/{app_id}/status", 409, status="withdrawn")

    def test_marking_as_sent_counts_and_stops(self):
        app_id = self.waiting("needs_you")
        self.post(f"/api/applications/{app_id}/form", action="submitted")
        self.assertEqual(self.get("/api/today")["autopilot"]["sent_today"], 1)
        self.refused(f"/api/applications/{app_id}/form", 409, action="retry")

    def test_finishing_opens_that_one_form(self):
        app_id = self.waiting("needs_you")
        browser = FakeBrowser(lambda plan: Outcome("submitted", "you pressed submit"))
        with mock.patch.object(type(self.pipeline), "forms", ApplyStage(self.pipeline, lambda: browser)):
            self.post(f"/api/applications/{app_id}/form", action="finish")
            for _ in range(100):
                if self.get("/api/run/status")["status"] != "running":
                    break
                time.sleep(0.02)
        self.assertEqual((self.app(app_id).status, browser.visible), ("sent", True))

    def test_unknown_actions_are_refused(self):
        self.refused(f"/api/applications/{self.waiting('needs_you')}/form", action="delete")
        self.refused("/api/applications/999/form", 404, action="retry")


class TestRunning(ApiTestCase):
    def test_nothing_is_live_unless_it_says_so(self):
        steps = {"send": "send", "apply": "apply", "followup": "run_followups", "respond": "respond",
                 "daily": "run_daily", "digest": "send_digest"}
        for stage, method in steps.items():
            for body, practice in (({}, True), ({"live": False}, True), ({"live": True}, False)):
                with self.subTest(stage, body=body), \
                        mock.patch.object(type(self.pipeline), method, return_value=[]) as call:
                    self.api._stage_callables(body)[stage]()
                    self.assertIs(call.call_args.kwargs["dry_run"], practice)

    def test_writing_during_a_run_says_so_at_once(self):
        job_id = self.app(self.add()).job_id
        self.api._lock.acquire()
        try:
            for path in ("draft", "answers"):
                self.assertIn("something else is running", self.refused(f"/api/jobs/{job_id}/{path}", 409))
        finally:
            self.api._lock.release()


class TestAutopilotApi(ApiTestCase):
    def test_reading_and_changing(self):
        state = self.post("/api/autopilot", apply_online=True, auto_approve_score=80)
        self.assertEqual((state["blocked_by"], state["rules"]["auto_approve_score"]), ("", 80))
        self.assertIn("score", self.refused("/api/autopilot", auto_approve_score=5))
        self.assertIn("paused", self.post("/api/autopilot", paused=True)["blocked_by"])

    def test_the_dashboard_cannot_flip_the_master_switch(self):
        self.refused("/api/autopilot", send_enabled=True)
        os.environ["SEND_ENABLED"] = "false"
        self.refused("/api/run/apply", 403, live=True)
        self.assertIn("SEND_ENABLED", self.get("/api/autopilot")["blocked_by"])


    def test_it_counts_undecided_matches_by_score(self):
        for name, score in (("a", 61), ("b", 64), ("c", 92), ("d", 40)):
            job = self._seed_job(company_name=name, external_id=name)
            self.pipeline.db.update_job_score(int(job.id), score, {})
            self.pipeline.db.set_job_status(int(job.id), "shortlisted")
        self.assertEqual(
            self.get("/api/autopilot")["matches"],
            [{"score": s, "count": {60: 2, 90: 1}.get(s, 0)} for s in range(60, 100, 5)],
        )


class TestCreditApi(ApiTestCase):
    def test_topping_up_then_switching_on(self):
        with mock.patch.dict(os.environ, {"OPENAI_API_KEY": "k", "WRITER": "auto"}):
            start = self.get("/api/credit")
            self.assertEqual((start["on"], start["working"], start["service"]), (False, False, "openai"))
            self.refused("/api/credit", on=True)
            with mock.patch.dict(os.environ, {"OPENAI_MODEL": "new-model"}):
                self.assertFalse(self.get("/api/credit")["priced"])
                self.assertIn("price", self.refused("/api/credit", on=True, left=5))
                with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "k"}):
                    now = self.get("/api/credit")
                    self.assertEqual((now["service"], now["priced"]), ("claude", True))
            self.post("/api/credit", left=4.99, keep=1)
            self.assertFalse(self.get("/api/credit")["on"])
            now = self.post("/api/credit", on=True)
            self.assertEqual((now["working"], now["applications_left"]), (True, 79))
            self.assertNotIn("k", now.values())
            self.assertFalse(self.post("/api/credit", on=False)["working"])


class TestAnsweringReplies(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.app_id = self.add()
        self.reply_id = self.pipeline.db.record_reply(Reply(
            application_id=self.app_id, from_addr="ama@acme.com", subject="Hello",
            snippet="Can we talk?", classification="interested", message_id="<m1>",
        ))
        self.pipeline.db.save_reply_draft(self.reply_id, "Re: Hello", "Yes, happy to.", "template")
        self.path = f"/api/replies/{self.reply_id}"
        self.sent = mock.patch.object(
            self.pipeline.mailer, "send", return_value=SendResult(ok=True, recipient="ama@acme.com")
        )
        self.send = self.sent.start()
        self.addCleanup(self.sent.stop)

    def test_the_edited_text_is_sent_once(self):
        self.post(self.path, action="send", body="Thursday works.")
        sent = self.send.call_args.kwargs
        self.assertEqual((sent["to"], sent["body"], sent["dry_run"]), ("ama@acme.com", "Thursday works.", False))
        self.assertEqual(sent["in_reply_to"], "<m1>")
        self.refused(self.path, 409, action="send", body="Again")
        self.assertEqual(self.send.call_count, 1)
        self.assertEqual(self.get("/api/today")["replies"], [])

    def test_a_failed_send_keeps_the_text_for_another_try(self):
        self.send.return_value = SendResult(ok=False, recipient="", error="mail server refused")
        self.assertIn("refused", self.refused(self.path, 502, action="send", body="Thursday works."))
        waiting = self.get("/api/today")["replies"][0]
        self.assertEqual(waiting["draft_body"], "Thursday works.")

    def test_one_that_may_have_gone_needs_a_clear_yes(self):
        self.send.return_value = SendResult(ok=False, recipient="", error="lost", unclear=True)
        self.refused(self.path, 502, action="send", body="Thursday works.")
        self.refused(self.path, 409, action="send", body="Thursday works.")
        self.assertEqual(self.get("/api/today")["replies_total"], 1)
        self.send.return_value = SendResult(ok=True, recipient="")
        self.post(self.path, action="send", body="Thursday works.", not_sent=True)
        self.assertEqual(self.send.call_count, 2)

    def test_nothing_goes_out_with_the_master_switch_off(self):
        with mock.patch.dict(os.environ, {"SEND_ENABLED": "false"}):
            self.refused(self.path, 403, action="send", body="Hi")
        self.send.assert_not_called()

    def test_empty_text_is_refused(self):
        self.refused(self.path, action="send", body="  ")
        self.send.assert_not_called()

    def test_marking_as_done_clears_it_without_sending(self):
        self.post(self.path, action="done")
        self.assertEqual(self.get("/api/today")["replies"], [])
        self.send.assert_not_called()


class TestLists(ApiTestCase):
    def ask(self, path, **query):
        return self.api.dispatch("GET", path, {k: [str(v)] for k, v in query.items()}, {})

    def test_pages_cover_everything_once(self):
        for n in range(23):
            self.add(f"company{n:02d}")
        for path, rows in (("/api/applications", "applications"), ("/api/jobs", "jobs")):
            pages = [self.ask(path, limit=10, offset=o) for o in (0, 10, 20)]
            self.assertEqual([len(p[rows]) for p in pages], [10, 10, 3])
            self.assertEqual({p["total"] for p in pages}, {23})
            self.assertEqual(len({row["id"] for p in pages for row in p[rows]}), 23)

    def test_the_total_follows_the_filter(self):
        self.add("acme")
        self.add("globex")
        self.add("acme two", status="draft")
        found = self.ask("/api/applications", search="ACME", status="approved")
        self.assertEqual((found["total"], len(found["applications"])), (1, 1))
        self.assertEqual(found["counts"]["all"], 2)
        self.assertEqual(self.ask("/api/jobs", search="acme")["total"], 2)

    def test_a_broken_page_number_is_refused(self):
        for query in ({"limit": "ten"}, {"offset": -1}, {"limit": 0}):
            with self.assertRaises(ApiError):
                self.ask("/api/applications", **query)

    def test_lists_leave_the_long_posting_text_out(self):
        self.add()
        self.assertNotIn("description", self.get("/api/jobs")["jobs"][0])
        self.assertNotIn("description", self.get("/api/applications")["applications"][0]["job"])


class TestSavedAnswers(unittest.TestCase):
    def test_editing_one_keeps_the_others(self):
        from jobseeker.llm import answers

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "answers.json"
            answers.save("teamwork", " We talk. ", path)
            answers.save("salary", "Open", path)
            data = json.loads(path.read_text())
            self.assertEqual((data["teamwork"]["answer"], data["salary"]["answer"]), ("We talk.", "Open"))
            self.assertIn("asked_as", data["teamwork"])
            for bad in ("nope", "_comment"):
                with self.assertRaises(ValueError):
                    answers.save(bad, "x", path)
            path.write_text("{broken")
            with self.assertRaises(ValueError):
                answers.save("salary", "x", path)
            self.assertEqual(path.read_text(), "{broken")


class TestSchedule(unittest.TestCase):
    def test_the_schedule_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = schedule.build("08:30", Path(tmp))
            self.assertEqual([d["Weekday"] for d in data["StartCalendarInterval"]], [1, 2, 3, 4, 5])
            self.assertEqual(data["ProgramArguments"][1:], ["-m", "jobseeker", "daily", "--live"])
            path = Path(tmp) / "x.plist"
            path.write_bytes(plistlib.dumps(data))
            with mock.patch.object(schedule, "plist_path", return_value=path):
                self.assertEqual(schedule.status()["at"], "08:30")
        for bad in ("8", "25:00", "09:60", "09:00; rm"):
            with self.assertRaises(ValueError):
                schedule.parse_time(bad)


if __name__ == "__main__":
    unittest.main()
