"""The submit stage: who gets applied to, how often, and what happens after."""

import json
import os
import smtplib
import threading
import unittest
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from unittest import mock

from jobseeker import autopilot
from jobseeker.apply import Field, question_key
from jobseeker.apply.browser import Outcome, SendRefused
from jobseeker.apply.matcher import Fill
from jobseeker.apply.stage import ApplyStage
from jobseeker.models import Application, ApplicationStatus, FormState, Reply
from jobseeker.outreach.inbox import IncomingMessage, InboxReader
from jobseeker.outreach.mailer import Mailer, SendResult
from jobseeker.outreach.responder import ReplyDraft
from tests.test_pipeline import PipelineTestCase

UUID = "a0b46de3-5617-41cc-8623-2be9b6fd6b49"
VISA = Field("1", "Do you need a visa? *", "radio", True, ["Yes", "No"])


class FakeBrowser:
    """Stands in for Chrome. `script` decides how each form ends."""

    def __init__(self, script):
        self.script, self.submitted, self.opened, self.visible = script, [], [], False

    @contextmanager
    def session(self):
        yield self

    def apply(self, url, plan, *, submit, before_submit, name, hand_over_seconds=0):
        self.opened.append(url)
        outcome = self.script(plan)
        if submit and outcome.status in {"submitted", "unclear"}:
            try:
                before_submit()
            except SendRefused as exc:
                return Outcome("refused", str(exc))
            self.submitted.append(url)
        return outcome


def always(status, reason=""):
    return lambda plan: Outcome(status, reason, [Fill(VISA, "No", "saved")])


def ask_visa(plan):
    made = plan([VISA])
    return Outcome("questions", "", [], made.questions) if made.questions else Outcome("submitted", "", made.fills)


class StageTestCase(PipelineTestCase):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.dict(os.environ, {"SEND_ENABLED": "true"})
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop("AUTO_APPROVE_SCORE", None)
        for target in ("jobseeker.apply.stage.available",):
            p = mock.patch(target, return_value=(True, ""))
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(ApplyStage, "_pause")
        p.start()
        self.addCleanup(p.stop)
        self.set(apply_online=True)

    def set(self, **changes):
        return autopilot.save(self.pipeline.db, self.settings, changes)

    def add(self, name="acme", *, score=90.0, url=None, status="approved"):
        job = self._seed_job(
            company_name=name, external_id=name,
            url=f"https://jobs.lever.co/{name}/{UUID}" if url is None else url,
        )
        self.pipeline.db.update_job_score(int(job.id), score, {})
        return self.pipeline.db.upsert_application(Application(
            job_id=int(job.id), company_id=job.company_id, channel="portal", status=status,
        ))

    def run_with(self, script, *, dry_run=False, **kwargs):
        browser = FakeBrowser(script)
        stage = ApplyStage(self.pipeline, lambda: browser)
        return stage.run(dry_run=dry_run, **kwargs), browser, stage

    def app(self, app_id):
        return self.pipeline.db.get_application(app_id)


class TestSwitches(StageTestCase):
    def assert_nothing_opened(self):
        self.add()
        result, browser, _ = self.run_with(always("submitted"))
        self.assertEqual((browser.opened, result.counts["submitted"]), ([], 0))
        self.assertTrue(result.messages)

    def test_off_by_default(self):
        self.assertFalse(autopilot.Autopilot().apply_online)

    def test_the_autopilot_switch(self):
        self.set(apply_online=False)
        self.assert_nothing_opened()

    def test_pausing(self):
        self.set(paused=True)
        self.assert_nothing_opened()

    def test_the_master_switch(self):
        os.environ["SEND_ENABLED"] = "false"
        self.assert_nothing_opened()

    def test_settings_are_checked(self):
        for bad in (
            {"daily_limit": 0}, {"daily_limit": 500}, {"daily_limit": True}, {"apply_online": "yes"},
            {"auto_approve_score": 10}, {"auto_approve_score": 101}, {"send_enabled": True},
        ):
            with self.subTest(bad), self.assertRaises(ValueError):
                self.set(**bad)


class TestChoosing(StageTestCase):
    def test_only_approved_and_good_enough(self):
        self.add("draft", status="draft")
        self.add("weak", score=30)
        good = self.add("good")
        _, browser, _ = self.run_with(always("submitted"))
        self.assertEqual(len(browser.submitted), 1)
        self.assertEqual(self.app(good).status, ApplicationStatus.SENT)
        self.assertTrue(self.app(good).sent_at)

    def test_an_unknown_site_is_handed_over_and_never_opened(self):
        app_id = self.add(url="https://careers.acme.test/1")
        _, browser, _ = self.run_with(always("submitted"))
        self.assertEqual(browser.opened, [])
        self.assertEqual(self.app(app_id).form_state, FormState.NEEDS_YOU)

    def test_one_application_per_company(self):
        self.add("acme")
        job = self._seed_job(company_name="acme", external_id="second", url=f"https://jobs.lever.co/acme/{UUID}")
        self.pipeline.db.update_job_score(int(job.id), 88, {})
        self.pipeline.db.upsert_application(Application(
            job_id=int(job.id), company_id=job.company_id, channel="portal", status="approved"))
        _, browser, _ = self.run_with(always("submitted"))
        self.assertEqual(len(browser.submitted), 1)

    def test_the_daily_limit(self):
        self.set(daily_limit=2)
        for n in range(4):
            self.add(f"co{n}")
        _, first, _ = self.run_with(always("submitted"))
        _, second, _ = self.run_with(always("submitted"))
        self.assertEqual((len(first.submitted), len(second.submitted)), (2, 0))

    def test_a_smaller_limit_for_one_run(self):
        for n in range(3):
            self.add(f"co{n}")
        _, browser, _ = self.run_with(always("submitted"), limit=1)
        self.assertEqual(len(browser.submitted), 1)

    def test_only_drafts_above_the_chosen_score_are_approved(self):
        self.set(auto_approve_score=85)
        low, high = self.add("low", score=84, status="draft"), self.add("high", score=85, status="draft")
        self.pipeline.auto_approve()
        self.assertEqual((self.app(low).status, self.app(high).status), ("draft", "approved"))

    def test_waiting_ones_do_not_use_up_the_limit(self):
        self.set(daily_limit=2)
        for n in range(5):
            self.add(f"co{n}", score=95 - n)
        turn = iter(["needs_you", "needs_you", "failed", "submitted", "submitted"])
        _, browser, _ = self.run_with(lambda plan: Outcome(next(turn), "x"))
        self.assertEqual(len(browser.submitted), 2)


class TestNeverTwice(StageTestCase):
    def test_a_sent_application_is_not_sent_again(self):
        self.add()
        self.run_with(always("submitted"))
        _, browser, _ = self.run_with(always("submitted"))
        self.assertEqual(browser.opened, [])

    def test_an_unclear_one_is_left_alone(self):
        app_id = self.add()
        self.run_with(always("unclear", "no answer"))
        self.assertEqual(self.app(app_id).form_state, FormState.UNCLEAR)
        _, browser, _ = self.run_with(always("submitted"))
        self.assertEqual(browser.opened, [])

    def test_a_crash_during_submit_becomes_unclear(self):
        app_id = self.add()
        old = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(timespec="seconds")
        self.pipeline.db.conn.execute(
            "UPDATE applications SET form_state='submitting', updated_at=? WHERE id=?", (old, app_id))
        _, browser, _ = self.run_with(always("submitted"))
        self.assertEqual(browser.opened, [])
        self.assertEqual(self.app(app_id).form_state, FormState.UNCLEAR)

    def test_parallel_runs_cannot_claim_the_same_one_or_pass_the_limit(self):
        ids = [self.add(f"co{n}") for n in range(6)]
        wins = []

        def grab(app_id):
            if self.pipeline.db.claim_application(app_id, "2000-01-01", 3):
                wins.append(app_id)

        threads = [threading.Thread(target=grab, args=(i,)) for i in ids + ids]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual((len(wins), len(set(wins))), (3, 3))

    def test_two_programs_cannot_both_apply_to_one_company(self):
        first = self.add("acme")
        job = self._seed_job(company_name="acme", external_id="second", url=f"https://jobs.lever.co/acme/{UUID}")
        second = self.pipeline.db.upsert_application(Application(
            job_id=int(job.id), company_id=job.company_id, channel="portal", status="approved"))
        claim = self.pipeline.db.claim_application
        self.assertEqual([claim(i, "2000-01-01", 9, 30) for i in (first, second)], [True, False])

    def test_one_already_sent_is_not_opened_to_finish(self):
        for status in ("sent", "withdrawn"):
            app_id = self.add(f"co{status}", status=status)
            browser = FakeBrowser(always("submitted"))
            ApplyStage(self.pipeline, lambda b=browser: b).finish(app_id)
            self.assertEqual((browser.opened, self.app(app_id).status), ([], status))

    def test_one_pressed_before_is_only_opened_again_after_a_clear_yes(self):
        app_id = self.add()
        self.pipeline.db.conn.execute(
            "UPDATE applications SET pressed_at='2026-01-01', form_state='needs_you' WHERE id=?", (app_id,))
        browser = FakeBrowser(always("submitted"))
        stage = ApplyStage(self.pipeline, lambda: browser)
        self.assertTrue(stage.finish(app_id).messages)
        self.assertEqual(browser.opened, [])
        stage.finish(app_id, not_received=True)
        self.assertEqual(self.app(app_id).status, "sent")

    def test_a_confirmation_counts_even_if_the_row_changed_after_the_press(self):
        app_id = self.add()

        class Late(FakeBrowser):
            def apply(inner, url, plan, *, before_submit, **kwargs):
                before_submit()
                self.pipeline.db.set_application_status(app_id, "approved", form_state="unclear")
                return Outcome("submitted")

        ApplyStage(self.pipeline, lambda: Late(None)).run(dry_run=False)
        self.assertEqual((self.app(app_id).status, self.app(app_id).form_state), ("sent", "submitted"))

    def test_one_marked_sent_by_hand_cannot_be_approved_again(self):
        app_id = self.add(status="failed")
        self.pipeline.db.conn.execute("UPDATE applications SET sent_at='2026-01-01' WHERE id=?", (app_id,))
        self.assertTrue(self.pipeline.approve([app_id]).messages)
        self.assertEqual(self.app(app_id).status, "failed")

    def test_a_failing_form_is_given_up_on(self):
        app_id = self.add()
        for _ in range(3):
            self.run_with(always("failed", "did not load"))
        self.assertEqual(self.app(app_id).form_state, FormState.NEEDS_YOU)
        _, browser, _ = self.run_with(always("submitted"))
        self.assertEqual(browser.opened, [])


    def test_a_decision_made_while_the_form_is_open_stands(self):
        for form_state, status in (("", "withdrawn"), ("needs_you", "approved"), ("submitting", "approved")):
            with self.subTest(form_state=form_state, status=status):
                app_id = self.add(f"co-{form_state}-{status}")

                def meanwhile(plan, app_id=app_id, form_state=form_state, status=status):
                    self.pipeline.db.set_application_status(app_id, status, form_state=form_state)
                    return Outcome("submitted")

                result, browser, _ = self.run_with(meanwhile)
                self.assertEqual((browser.submitted, result.counts["submitted"]), ([], 0))
                self.assertEqual((self.app(app_id).status, self.app(app_id).form_state), (status, form_state))

    def test_a_practice_run_does_not_undo_a_live_one(self):
        app_id = self.add()

        def meanwhile(plan):
            self.pipeline.db.set_application_status(app_id, "sent", form_state="submitted", sent_at="2026-01-01")
            return Outcome("ready")

        self.run_with(meanwhile, dry_run=True)
        self.assertEqual(self.app(app_id).status, ApplicationStatus.SENT)

    def test_pausing_while_a_form_is_being_filled_stops_it(self):
        for change in ({"paused": True}, {"apply_online": False}):
            with self.subTest(change):
                self.set(paused=False, apply_online=True)
                app_id = self.add(f"co{next(iter(change))}")

                def meanwhile(plan, change=change):
                    self.set(**change)
                    return Outcome("submitted")

                _, browser, _ = self.run_with(meanwhile)
                self.assertEqual((browser.submitted, self.app(app_id).form_state), ([], FormState.READY))

    def test_an_unclear_one_cannot_be_opened_again(self):
        app_id = self.add()
        _, _, stage = self.run_with(always("unclear"))
        self.assertTrue(stage.finish(app_id).messages)
        self.assertEqual(self.app(app_id).form_state, FormState.UNCLEAR)

    def test_one_opened_by_hand_stays_with_the_applicant(self):
        app_id = self.add()
        ApplyStage(self.pipeline, lambda: FakeBrowser(always("failed", "closed"))).finish(app_id)
        self.assertEqual(self.app(app_id).form_state, FormState.NEEDS_YOU)
        _, browser, _ = self.run_with(always("submitted"))
        self.assertEqual(browser.opened, [])

    def test_unclear_ones_count_towards_the_limits(self):
        self.set(daily_limit=1)
        self.add("acme")
        self.run_with(always("unclear"))
        self.add("globex")
        _, browser, _ = self.run_with(always("submitted"))
        self.assertEqual(browser.opened, [])
        self.set(daily_limit=5)
        job = self._seed_job(company_name="acme", external_id="b", url=f"https://jobs.lever.co/acme/{UUID}")
        self.pipeline.db.update_job_score(int(job.id), 90, {})
        self.pipeline.db.upsert_application(Application(
            job_id=int(job.id), company_id=job.company_id, channel="portal", status="approved"))
        _, browser, _ = self.run_with(always("submitted"))
        self.assertEqual([u for u in browser.opened if "acme" in u], [])


class TestQuestions(StageTestCase):
    def test_asked_once_answered_once_then_applied_everywhere(self):
        ids = [self.add(f"co{n}") for n in range(3)]
        _, browser, stage = self.run_with(ask_visa)
        self.assertEqual(browser.submitted, [])
        open_now = stage.questions()
        self.assertEqual((len(open_now), len(open_now[0]["for"])), (1, 3))
        self.assertEqual(open_now[0]["label"], "Do you need a visa?")

        self.assertEqual(stage.answer(open_now[0]["id"], "no", True)["released"], 3)
        self.assertEqual(stage.questions(), [])
        _, browser, _ = self.run_with(ask_visa)
        self.assertEqual(len(browser.submitted), 3)
        receipt = json.loads(self.app(ids[0]).form_receipt)
        self.assertEqual(receipt[0]["answer"], "No")
        self.assertEqual(len(self.pipeline.db.kept_answers()), 1)

    def test_an_answer_that_leans_on_this_form_stays_here_whatever_is_ticked(self):
        for n, item in enumerate((
            Field("1", "If yes, please explain", "text", True),
            Field("1", "I have no convictions. I agree", "checkbox", True, ["I agree"]),
        )):
            with self.subTest(item.label):
                self.add(f"a{n}")
                self.add(f"b{n}")
                _, _, stage = self.run_with(
                    lambda plan, item=item: Outcome("questions", "", [], plan([item]).questions))
                waiting = [q for q in stage.questions() if q["label"] == item.label]
                self.assertTrue(waiting)
                self.assertEqual({(q["reusable"], len(q["for"])) for q in waiting}, {(False, 1)})
                self.assertEqual(stage.answer(waiting[0]["id"], "I agree", True)["released"], 1)
        self.assertEqual(self.pipeline.db.kept_answers(), [])

    def test_an_answer_for_one_application_stays_there(self):
        self.add("a")
        self.add("b")
        _, _, stage = self.run_with(ask_visa)
        self.assertEqual(stage.answer(stage.questions()[0]["id"], "Yes", False)["released"], 1)
        self.assertEqual(len(stage.questions()), 1)

    def test_an_answer_must_fit(self):
        self.add()
        _, _, stage = self.run_with(ask_visa)
        for bad in ("Maybe", "", "   "):
            with self.subTest(bad), self.assertRaises(ValueError):
                stage.answer(stage.questions()[0]["id"], bad, True)

    def test_the_same_question_is_not_asked_in_circles(self):
        app_id = self.add()
        self.run_with(ask_visa)
        stage = ApplyStage(self.pipeline)
        stage.answer(stage.questions()[0]["id"], "No", True)
        self.run_with(lambda plan: Outcome("questions", "", [], [VISA]))
        self.assertEqual(self.app(app_id).form_state, FormState.NEEDS_YOU)

    def test_a_practice_run_collects_questions_and_submits_nothing(self):
        os.environ["SEND_ENABLED"] = "false"
        self.add()
        _, browser, stage = self.run_with(ask_visa, dry_run=True)
        self.assertEqual((len(stage.questions()), browser.submitted), (1, []))

    def test_forgetting_an_answer(self):
        self.add()
        _, _, stage = self.run_with(ask_visa)
        stage.answer(stage.questions()[0]["id"], "No", True)
        self.pipeline.db.forget_answer(question_key(VISA.label, "acme"))
        self.assertEqual(self.pipeline.db.kept_answers(), [])


class TestAfterwards(StageTestCase):
    def message(self, subject, sender="Acme Hiring", body="About your application"):
        return IncomingMessage(
            uid="1", from_addr="no-reply@us.greenhouse-mail.io", from_name=sender, subject=subject,
            body=body, in_reply_to="", references="")

    def test_a_reply_finds_the_form_application(self):
        app_id = self.add("Acme")
        self.run_with(always("submitted"))
        match = InboxReader.match_application(self.pipeline.db, self.message("Next steps"))
        self.assertEqual(match.id, app_id)
        for other in (
            self.message("Next steps", sender="Globex"),
            self.message("Our winter sale", body="Everything is 20% off"),
        ):
            self.assertIsNone(InboxReader.match_application(self.pipeline.db, other))

    def test_a_reply_never_lands_on_the_wrong_application(self):
        waiting = self.add("Globex")
        self.add("Acme")
        self.run_with(lambda plan: Outcome("submitted"), limit=2)
        self.pipeline.db.conn.execute(
            "UPDATE applications SET sent_at='', status='approved', form_state='' WHERE id=?", (waiting,))
        find = InboxReader.match_application
        self.assertIsNone(find(self.pipeline.db, self.message("Next steps", sender="Globex Hiring")))
        self.assertIsNone(find(self.pipeline.db, self.message("Next steps", sender="Acmeville Hiring")))

    def test_a_reply_settles_an_unclear_one(self):
        app_id = self.add("Acme")
        self.run_with(always("unclear"))
        reader = mock.Mock(ready=lambda: (True, ""), fetch_recent=lambda days: [
            self.message("Thank you for applying to Acme", body="We have received your application")],
            match_application=InboxReader.match_application)
        with mock.patch("jobseeker.pipeline.InboxReader", return_value=reader):
            self.pipeline.sync_replies()
        self.assertEqual(self.app(app_id).status, ApplicationStatus.SENT)

    def test_a_closed_posting_is_dropped(self):
        app_id = self.add()
        self.run_with(always("closed", "gone"))
        self.assertEqual(self.app(app_id).status, ApplicationStatus.WITHDRAWN)


class TestDaily(StageTestCase):
    def test_a_broken_step_does_not_stop_the_day(self):
        with (
            mock.patch.object(type(self.pipeline), "discover", side_effect=RuntimeError("no network")),
            mock.patch.object(type(self.pipeline), "apply") as apply,
        ):
            apply.return_value = mock.Mock(messages=[], counts={})
            stages = self.pipeline.run_daily(dry_run=False)
        self.assertIn("no network", stages[0].messages[0])
        apply.assert_called_once_with(dry_run=False)

    def test_only_a_live_day_that_is_not_paused_sends(self):
        steps = ("apply", "send", "run_followups", "respond")
        for paused, dry_run, practice in ((False, False, False), (True, False, True), (False, True, True)):
            with self.subTest(paused=paused, dry_run=dry_run):
                self.set(paused=paused)
                with mock.patch.multiple(
                    type(self.pipeline), discover=mock.Mock(side_effect=RuntimeError("x")),
                    **{s: mock.Mock(return_value=mock.Mock(messages=[], counts={})) for s in steps},
                ):
                    self.pipeline.run_daily(dry_run=dry_run)
                    for step in steps:
                        getattr(type(self.pipeline), step).assert_called_once_with(dry_run=practice)

    def test_what_the_day_did_is_kept_for_the_first_screen(self):
        found = mock.Mock(messages=[], counts={"new": 7})
        with (
            mock.patch.object(type(self.pipeline), "discover", return_value=found),
            mock.patch.object(type(self.pipeline), "apply", return_value=mock.Mock(messages=[], counts={})),
        ):
            self.pipeline.run_daily(dry_run=False)
        last = json.loads(self.pipeline.db.get_setting("last_daily", "null"))
        self.assertEqual((last["live"], last["found"], last["applied"]), (True, 7, 0))

    def test_drafting_moves_past_the_top_jobs(self):
        for n in range(30):
            self.add(f"done{n}", score=95)
        self._seed_job(company_name="fresh", external_id="fresh")
        job = self.pipeline.db.list_jobs(search="fresh")[0]
        self.pipeline.db.update_job_score(int(job.id), 70, {})
        self.assertEqual(self.pipeline.draft(limit=2).counts["drafted"], 1)


class TestEmails(StageTestCase):
    """The same promises for applications and answers that go by email."""

    def setUp(self):
        super().setUp()
        self.mail = mock.patch.object(self.pipeline.mailer, "send").start()
        self.mail.return_value = SendResult(ok=True, recipient="x", message_id="<1>", sent_at="2026-01-02")
        for target in ("jobseeker.util.dns.address_deliverable",):
            mock.patch(target, return_value=(True, "")).start()
        mock.patch.object(self.pipeline.mailer, "pace").start()
        self.addCleanup(mock.patch.stopall)

    def email(self, name="acme"):
        job = self._seed_job(company_name=name, external_id=name)
        self.pipeline.db.update_job_score(int(job.id), 90, {})
        return self.pipeline.db.upsert_application(Application(
            job_id=int(job.id), company_id=job.company_id, channel="email", status="approved",
            recipient_email=f"jobs@{name}.com", subject="Hello", body="Hi"))

    def reply(self):
        reply_id = self.pipeline.db.record_reply(Reply(
            application_id=self.email(), from_addr="ama@acme.com", subject="Hello",
            snippet="Can we talk?", classification="interested"))
        return reply_id, lambda: self.pipeline.db.get_reply(reply_id)

    def test_two_runs_send_it_once(self):
        app_id = self.email()

        def other_run(**_):
            self.pipeline.send(dry_run=False)
            return SendResult(ok=True, recipient="x", message_id="<1>", sent_at="2026-01-02")

        self.mail.side_effect = other_run
        self.pipeline.send(dry_run=False)
        self.assertEqual((self.mail.call_count, self.app(app_id).status), (1, "sent"))

    def test_one_that_may_have_gone_is_never_sent_again(self):
        app_id = self.email()
        self.mail.return_value = SendResult(ok=False, recipient="x", error="lost", unclear=True)
        self.pipeline.send(dry_run=False)
        self.pipeline.send(dry_run=False)
        self.assertEqual((self.mail.call_count, self.app(app_id).form_state), (1, FormState.UNCLEAR))

    def test_a_refused_one_can_be_approved_and_tried_again(self):
        app_id = self.email()
        self.mail.return_value = SendResult(ok=False, recipient="x", error="no such user")
        self.pipeline.send(dry_run=False)
        self.assertEqual(self.app(app_id).status, "failed")
        self.pipeline.approve([app_id])
        self.pipeline.send(dry_run=False)
        self.assertEqual(self.mail.call_count, 2)

    def test_the_master_switch_leaves_it_ready(self):
        app_id = self.email()
        os.environ["SEND_ENABLED"] = "false"
        self.mail.return_value = SendResult(ok=True, recipient="x", dry_run=True)
        self.pipeline.send(dry_run=False)
        self.assertEqual((self.app(app_id).status, self.app(app_id).form_state), ("approved", ""))

    def test_pause_covers_follow_ups_and_answers(self):
        app_id = self.email()
        self.pipeline.db.set_application_status(app_id, "sent", sent_at="2026-01-01", message_id="<1>")
        self.pipeline.db.schedule_followup(app_id, 1, "2026-01-02")
        self.set(paused=True)
        self.pipeline.run_followups(dry_run=False)
        self.mail.assert_not_called()
        self.set(paused=False)
        self.pipeline.run_followups(dry_run=False)
        self.pipeline.run_followups(dry_run=False)
        self.assertEqual(self.mail.call_count, 1)

    def test_pause_covers_first_emails(self):
        self.email("one")
        self.email("two")
        self.set(paused=True)
        self.pipeline.send(dry_run=False)
        self.mail.assert_not_called()
        self.set(paused=False)

        def pause(**_):
            self.set(paused=True)
            return SendResult(ok=True, recipient="x", message_id="<1>", sent_at="2026-01-02")

        self.mail.side_effect = pause
        self.pipeline.send(dry_run=False)
        self.assertEqual(self.mail.call_count, 1)

    def chase(self, name="acme", steps=(1,)):
        app_id = self.email(name)
        self.pipeline.db.set_application_status(app_id, "sent", sent_at="2026-01-01", message_id="<1>")
        for step in steps:
            self.pipeline.db.schedule_followup(app_id, step, f"2026-01-0{step + 1}")
        return app_id

    def test_pausing_stops_the_rest_of_the_follow_ups(self):
        self.chase("one")
        self.chase("two")

        def pause(**_):
            self.set(paused=True)
            return SendResult(ok=True, recipient="x", message_id="<1>", sent_at="2026-01-02")

        self.mail.side_effect = pause
        self.pipeline.run_followups(dry_run=False)
        self.assertEqual(self.mail.call_count, 1)

    def test_a_follow_up_goes_once(self):
        self.chase()

        def other_run(**_):
            self.pipeline.run_followups(dry_run=False)
            return SendResult(ok=True, recipient="x", message_id="<1>", sent_at="2026-01-02")

        self.mail.side_effect = other_run
        self.pipeline.run_followups(dry_run=False)
        self.assertEqual(self.mail.call_count, 1)

    def test_a_follow_up_that_failed_is_tried_again_and_an_unclear_one_is_not(self):
        for unclear, calls in ((True, 1), (False, 2)):
            with self.subTest(unclear=unclear):
                self.mail.reset_mock()
                self.chase(f"co{unclear}")
                self.mail.return_value = SendResult(ok=False, recipient="x", error="no", unclear=unclear)
                self.pipeline.run_followups(dry_run=False)
                self.pipeline.run_followups(dry_run=False)
                self.assertEqual(self.mail.call_count, calls)
                self.pipeline.db.conn.execute("UPDATE followups SET status='cancelled'")

    def test_two_late_follow_ups_do_not_go_out_together(self):
        self.chase(steps=(1, 2))
        good = self.mail.return_value
        self.mail.return_value = SendResult(ok=False, recipient="x", error="lost", unclear=True)
        self.pipeline.run_followups(dry_run=False)
        self.mail.return_value = good
        self.pipeline.run_followups(dry_run=False)
        self.assertEqual(self.mail.call_count, 1)
        self.pipeline.db.conn.execute("UPDATE followups SET sent_at='2026-01-02' WHERE sequence_no=1")
        self.pipeline.run_followups(dry_run=False)
        self.assertEqual(self.mail.call_count, 2)

    def test_nobody_on_the_do_not_write_list_is_chased(self):
        self.chase()
        self.pipeline.db.add_suppression("jobs@acme.com", "asked")
        self.pipeline.run_followups(dry_run=False)
        self.mail.assert_not_called()

    def test_answers_wait_while_paused_and_an_unclear_one_is_not_repeated(self):
        reply_id, now = self.reply()
        good = ReplyDraft("Re: Hello", "Yes", "template", False)
        with mock.patch("jobseeker.pipeline.draft_reply", return_value=good), \
                mock.patch("jobseeker.pipeline.auto_send_allowed", return_value=(True, "")):
            self.set(paused=True)
            self.mail.return_value = SendResult(ok=True, recipient="x", dry_run=True)
            self.pipeline.respond(dry_run=False)
            self.assertTrue(all(c.kwargs["dry_run"] for c in self.mail.call_args_list))
            self.set(paused=False)
            for unclear, after in ((False, "draft"), (True, "unclear")):
                self.pipeline.db.conn.execute("UPDATE replies SET draft_status='none'")
                self.mail.return_value = SendResult(ok=False, recipient="x", error="no", unclear=unclear)
                self.pipeline.respond(dry_run=False)
                self.assertEqual(now().draft_status, after)

    def test_an_answer_sent_from_the_dashboard_is_not_sent_again_by_a_run(self):
        reply_id, now = self.reply()

        def meanwhile(*args, **kwargs):
            self.pipeline.db.claim_reply(reply_id, "mine")
            return ReplyDraft("Re: Hello", "theirs", "template", False)

        with mock.patch("jobseeker.pipeline.draft_reply", side_effect=meanwhile), \
                mock.patch("jobseeker.pipeline.auto_send_allowed", return_value=(True, "")):
            self.pipeline.respond(dry_run=False)
        self.mail.assert_not_called()
        self.assertEqual((now().draft_status, now().draft_body), ("sending", "mine"))

    def test_an_answer_cut_off_by_a_crash_is_brought_back(self):
        reply_id, now = self.reply()
        self.pipeline.db.claim_reply(reply_id, "mine")
        self.pipeline.db.recover_stuck("2000-01-01")
        self.assertEqual(now().draft_status, "sending")
        self.pipeline.db.recover_stuck("2999-01-01")
        self.assertEqual(now().draft_status, "unclear")
        self.assertFalse(self.pipeline.db.claim_reply(reply_id, "again"))
        self.assertTrue(self.pipeline.db.claim_reply(reply_id, "again", not_sent=True))

    def test_private_mail_is_never_shown_to_ai(self):
        self.email()
        self.pipeline.db.conn.execute("UPDATE applications SET status='sent', sent_at='2026-01-01'")
        inbox = [
            IncomingMessage("1", "mum@home.org", "Mum", "Sunday lunch", "Are you coming?", "", "", "<a>"),
            IncomingMessage("2", "ama@acme.com", "Ama", "Hello", "A note about you", "", "", "<b>"),
        ]
        reader = mock.Mock(ready=lambda: (True, ""), fetch_recent=lambda days: inbox,
                           match_application=InboxReader.match_application)
        with (
            mock.patch("jobseeker.pipeline.InboxReader", return_value=reader),
            mock.patch("jobseeker.outreach.inbox.provider.active", return_value=True),
            mock.patch("jobseeker.outreach.inbox._classify_with_ai", return_value="other") as ai,
        ):
            self.pipeline.sync_replies()
            self.pipeline.sync_replies()
        ai.assert_called_once_with("Hello", "A note about you")
        self.assertEqual(self.pipeline.db.list_replies()[0].message_id, "<b>")


class TestMailServer(unittest.TestCase):
    def outcome(self, during=None, on_close=None, subject="Re: Hello", port=465):
        class Server:
            def __init__(self, *a, **k): self.sent = []
            def __enter__(self): return self
            def __exit__(self, *a):
                if on_close and not a[0]:
                    raise on_close
            def login(self, *a): pass
            def starttls(self, **k): pass
            def send_message(self, message):
                if during:
                    raise during
        with mock.patch.dict(os.environ, {"SEND_ENABLED": "true"}), \
                mock.patch(f"jobseeker.outreach.mailer.smtplib.{'SMTP_SSL' if port == 465 else 'SMTP'}", Server):
            return Mailer(sender_email="me@example.com", password="x", port=port).send(
                to="you@example.com", subject=subject, body="Hi", dry_run=False)

    def test_what_each_ending_means(self):
        cases = (
            ({}, True, False),
            ({"on_close": TimeoutError()}, True, False),
            ({"during": TimeoutError()}, False, True),
            ({"during": smtplib.SMTPServerDisconnected()}, False, True),
            ({"during": smtplib.SMTPDataError(550, b"no")}, False, False),
            ({"during": smtplib.SMTPRecipientsRefused({})}, False, False),
            ({"subject": "Re: a long\r\n subject\nBcc: x@y.z"}, True, False),
        )
        for kwargs, ok, unclear in cases:
            for port in (465, 587):
                with self.subTest(kwargs, port=port):
                    got = self.outcome(**kwargs, port=port)
                    self.assertEqual((got.ok, got.unclear), (ok, unclear), got.error)


if __name__ == "__main__":
    unittest.main()
