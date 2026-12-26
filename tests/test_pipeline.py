"""End to end behaviour of the database, drafting and the send guardrails."""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from jobseeker.config import Settings
from jobseeker.db import POSTING_CLOSED, Database
from jobseeker.models import Application, ApplicationStatus, Company, Job, JobStatus
from jobseeker.pipeline import Pipeline

FRONTEND_JD = (
    "You will build interfaces in React and TypeScript with Tailwind CSS. "
    "You will own CI/CD deployments and write tests with Vitest. "
    "This role is fully remote and open to candidates anywhere. " * 6
)


class PipelineTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.settings = Settings(
            profile_path="data/profile.example.json",
            boards_path="data/boards.json",
            db_path=str(root / "test.db"),
            letters_dir=str(root / "letters"),
            cv_dir=str(root / "cv"),
            writer="template",
        )
        self.pipeline = Pipeline(self.settings)

    def tearDown(self):
        self.tmp.cleanup()

    def _seed_job(self, **overrides) -> Job:
        defaults = dict(
            title="Frontend Engineer",
            company_name="Acme Systems",
            source="test",
            external_id="acme-1",
            description=FRONTEND_JD,
            location="Remote",
            remote=1,
            posted_at="2026-08-20T00:00:00Z",
        )
        defaults.update(overrides)
        job = Job(**defaults)
        job.company_id = self.pipeline.db.upsert_company(Company(name=job.company_name))
        job_id, _ = self.pipeline.db.upsert_job(job)
        stored = self.pipeline.db.get_job(job_id)
        assert stored is not None
        return stored


class TestPersistence(PipelineTestCase):
    def test_a_new_database_never_gets_an_old_ones_connection(self):
        for n in range(50):
            db = Database(Path(self.tmp.name) / f"{n}.db")
            self.assertEqual(db.get_setting("mine", ""), "")
            db.set_setting("mine", "yes")
            del db

    def test_jobs_are_deduplicated_by_source_and_id(self):
        self._seed_job()
        _, was_new = self.pipeline.db.upsert_job(
            Job(title="Frontend Engineer", company_name="Acme Systems", source="test", external_id="acme-1")
        )
        self.assertFalse(was_new)
        self.assertEqual(len(self.pipeline.db.list_jobs()), 1)

    def test_scoring_shortlists_a_good_job(self):
        job = self._seed_job()
        score = self.pipeline.score_one(job)
        self.assertGreater(score, 60)
        self.assertEqual(self.pipeline.db.get_job(int(job.id)).status, JobStatus.SHORTLISTED)


class TestClosedJobs(PipelineTestCase):
    """What a company stops listing is retired, and nothing else is."""

    def _discover(self, *listed: tuple[str, str], source: str = "greenhouse", fetch=None):
        """A run where the source lists these (company, id) pairs."""
        found = [
            Job(title=f"Engineer {ref}", company_name=company, source=source, external_id=ref)
            for company, ref in listed
        ]
        with mock.patch("jobseeker.pipeline.get_source", return_value=fetch or (lambda **_: found)):
            return self.pipeline.discover([source])

    def _state(self, ref: str) -> tuple[str, str | None]:
        row = self.pipeline.db.one(
            "SELECT j.status, a.status AS app FROM jobs j LEFT JOIN applications a ON a.job_id = j.id "
            "WHERE j.external_id = ?", (ref,),
        )
        return row["status"], row["app"]

    def _apply(self, ref: str, status: str, **columns) -> None:
        db = self.pipeline.db
        job_id = db.one("SELECT id FROM jobs WHERE external_id = ?", (ref,))["id"]
        app_id = db.upsert_application(Application(job_id=job_id, status=status))
        with db.tx() as conn:
            conn.execute("UPDATE jobs SET status = 'drafted' WHERE id = ?", (job_id,))
            for column, value in columns.items():
                conn.execute(f"UPDATE applications SET {column} = ? WHERE id = ?", (value, app_id))

    def test_a_job_no_longer_listed_closes_with_its_unsent_application(self):
        self._discover(("Acme", "a1"), ("Acme", "a2"))
        self._apply("a1", "approved", form_state="questions")
        result = self._discover(("Acme", "a2"))
        self.assertEqual(result.counts["closed"], 1)
        self.assertEqual(self._state("a1"), ("expired", "withdrawn"))
        self.assertEqual(self._state("a2"), ("new", None))
        row = self.pipeline.db.one("SELECT form_state, form_note FROM applications")
        self.assertEqual((row["form_state"], row["form_note"]), ("", POSTING_CLOSED))

    def test_a_company_that_came_back_empty_is_left_alone(self):
        self._discover(("Acme", "a1"), ("Beta", "b1"))
        self.assertEqual(self._discover(("Beta", "b1")).counts["closed"], 0)
        self.assertEqual(self._discover().counts["closed"], 0)
        self.assertEqual(self._state("a1"), ("new", None))

    def test_a_source_that_failed_closes_nothing(self):
        self._discover(("Acme", "a1"))
        self._discover(fetch=mock.Mock(side_effect=OSError("down")))
        self.assertEqual(self._state("a1"), ("new", None))

    def test_a_source_that_lists_only_some_jobs_closes_nothing(self):
        self._discover(("Acme", "a1"), source="remoteok")
        self._discover(("Acme", "a2"), source="remoteok")
        self.assertEqual(self._state("a1"), ("new", None))

    def test_the_same_company_on_another_source_is_left_alone(self):
        self._discover(("Acme", "a1"), source="lever")
        self._discover(("Acme", "a2"), source="greenhouse")
        self.assertEqual(self._state("a1"), ("new", None))

    def test_a_listed_job_merged_as_a_duplicate_does_not_close(self):
        self._discover(("Acme", "a1"), ("Acme", "a2"))
        with mock.patch("jobseeker.pipeline.dedupe", side_effect=lambda jobs: jobs[:1]):
            self._discover(("Acme", "a1"), ("Acme", "a2"))
        self.assertEqual(self._state("a2"), ("new", None))

    def test_what_may_have_reached_the_company_is_never_withdrawn(self):
        now = "2026-12-01T00:00:00Z"
        cases = {
            "sent": dict(status="sent", sent_at=now),
            "going": dict(status="approved", form_state="submitting", pressed_at=now),
            "unsure": dict(status="approved", form_state="unclear", pressed_at=now),
            "pressed": dict(status="failed", pressed_at=now),
            "unsure, no time kept": dict(status="approved", form_state="unclear"),
            "talking": dict(status="interview", sent_at=now),
        }
        self._discover(("Acme", "open"), *(("Acme", ref) for ref in cases))
        for ref, columns in cases.items():
            self._apply(ref, columns.pop("status"), **columns)
        before = {ref: self._state(ref)[1] for ref in cases}
        self._discover(("Acme", "open"))
        self.assertEqual({ref: self._state(ref)[1] for ref in cases}, before)

    def test_a_job_listed_again_comes_back_as_a_draft(self):
        self._discover(("Acme", "a1"), ("Acme", "a2"), ("Acme", "a3"))
        self._apply("a1", "approved")
        self._discover(("Acme", "a3"))
        self._discover(("Acme", "a1"), ("Acme", "a2"), ("Acme", "a3"))
        self.assertEqual(self._state("a1"), ("drafted", "draft"))
        self.assertEqual(self._state("a2"), ("new", None))
        self.assertEqual(self.pipeline.db.one("SELECT form_note FROM applications")["form_note"], "")

    def test_a_board_that_was_not_read_whole_keeps_its_jobs(self):
        """Two boards can carry one company's name, and only one may have failed."""
        def boards(*jobs, bad=()):
            def fetch(unread, **_):
                unread.update(bad)
                return [
                    Job(title=ref, company_name="Acme", source="greenhouse", external_id=ref, url=url)
                    for ref, url in jobs
                ]
            return fetch
        us = ("u1", "https://boards.greenhouse.io/acme/jobs/1")
        eu = ("e1", "https://boards.greenhouse.io/acme-eu/jobs/2")
        self._discover(fetch=boards(us, eu))
        self._discover(fetch=boards(us, bad=["acme-eu"]))
        self.assertEqual(self._state("e1"), ("new", None))
        self._discover(fetch=boards(us, bad=["other"]))
        self.assertEqual(self._state("e1"), ("expired", None))

    def test_a_form_that_was_gone_is_not_reopened_by_a_stale_listing(self):
        self._discover(("Acme", "a1"))
        self._apply("a1", "withdrawn", form_note="the posting has been taken down")
        with self.pipeline.db.tx() as conn:
            conn.execute("UPDATE jobs SET status = 'expired'")
        self._discover(("Acme", "a1"))
        self.assertEqual(self._state("a1"), ("expired", "withdrawn"))

    def test_one_the_applicant_withdrew_stays_withdrawn(self):
        self._discover(("Acme", "a1"), ("Acme", "a2"))
        self._apply("a1", "withdrawn")
        self._discover(("Acme", "a2"))
        self._discover(("Acme", "a1"), ("Acme", "a2"))
        self.assertEqual(self._state("a1")[1], "withdrawn")


class TestDrafting(PipelineTestCase):
    def test_drafting_produces_documents_and_clean_copy(self):
        job = self._seed_job()
        self.pipeline.score_one(job)
        application = self.pipeline.draft_one(self.pipeline.db.get_job(int(job.id)))

        self.assertTrue(Path(application.cover_letter_path).exists())
        self.assertTrue(Path(application.cv_path).exists())
        self.assertIn("Acme Systems", application.body)
        for dash in "—–":
            self.assertNotIn(dash, application.body)
            self.assertNotIn(dash, application.subject)

    def test_a_job_without_a_contact_routes_to_the_portal(self):
        job = self._seed_job()
        self.pipeline.score_one(job)
        application = self.pipeline.draft_one(self.pipeline.db.get_job(int(job.id)))
        self.assertEqual(application.channel, "portal")


class TestSendGuardrails(PipelineTestCase):
    def _approved_application(self) -> tuple[Application, Job]:
        job = self._seed_job()
        self.pipeline.score_one(job)
        job = self.pipeline.db.get_job(int(job.id))
        application = self.pipeline.draft_one(job)
        application.recipient_email = "careers@acme.test"
        application.channel = "email"
        application.status = ApplicationStatus.APPROVED
        self.pipeline.db.upsert_application(application)
        stored = self.pipeline.db.get_application(int(application.id))
        return stored, job

    def test_a_draft_is_never_sent(self):
        job = self._seed_job()
        self.pipeline.score_one(job)
        application = self.pipeline.draft_one(self.pipeline.db.get_job(int(job.id)))
        reason = self.pipeline._send_guardrails(application, job)
        self.assertIn("not approved", reason)

    def test_suppressed_recipients_are_blocked(self):
        application, job = self._approved_application()
        self.pipeline.db.add_suppression("@acme.test", "asked not to be contacted")
        self.assertIn("suppression", self.pipeline._send_guardrails(application, job))

    def test_a_low_score_is_blocked_from_sending(self):
        application, job = self._approved_application()
        self.pipeline.db.update_job_score(int(job.id), 20.0, {})
        job = self.pipeline.db.get_job(int(job.id))
        self.assertIn("below the send threshold", self.pipeline._send_guardrails(application, job))

    def test_send_defaults_to_a_dry_run(self):
        self._approved_application()
        result = self.pipeline.send(dry_run=True)
        self.assertEqual(result.counts["sent"], 0)
        self.assertTrue(
            any(item["status"] in {"dry_run", "blocked"} for item in result.items)
        )
        # Nothing may be marked sent by a dry run.
        self.assertEqual(self.pipeline.db.funnel()["sent"], 0)


class TestSendQueue(PipelineTestCase):
    """An item that cannot go out must never hold up one that can."""

    def _approved(self, name: str, *, channel: str, score: float) -> int:
        job = self._seed_job(company_name=name, external_id=name)
        self.pipeline.db.update_job_score(int(job.id), score, {})
        return self.pipeline.db.upsert_application(
            Application(
                job_id=int(job.id),
                company_id=job.company_id,
                channel=channel,
                status=ApplicationStatus.APPROVED,
                recipient_email=f"jobs@{name}.test" if channel == "email" else "",
                subject="Hello",
                body="Body",
            )
        )

    def _send(self, **kwargs):
        ok = SimpleNamespace(
            ok=True, dry_run=False, sent_at="2026-08-20T00:00:00+00:00", message_id="m", error=""
        )
        with (
            mock.patch.object(self.pipeline.mailer, "send", return_value=ok) as sender,
            mock.patch.object(self.pipeline.mailer, "pace"),
            mock.patch("jobseeker.util.dns.address_deliverable", return_value=(True, "")),
        ):
            return self.pipeline.send(dry_run=False, **kwargs), sender

    def test_portal_applications_do_not_take_email_slots(self):
        for n in range(40):
            self._approved(f"portal{n}", channel="portal", score=95)
        for n in range(3):
            self._approved(f"mail{n}", channel="email", score=70)
        result, _ = self._send()
        self.assertEqual(result.counts["sent"], 3)
        self.assertEqual(result.counts["blocked"], 0)

    def test_blocked_emails_do_not_take_slots_either(self):
        for n in range(4):
            self._approved(f"blocked{n}", channel="email", score=95)
            self.pipeline.db.add_suppression(f"@blocked{n}.test")
        for n in range(3):
            self._approved(f"mail{n}", channel="email", score=70)
        result, _ = self._send(limit=2)
        self.assertEqual(result.counts["sent"], 2)
        self.assertEqual(result.counts["blocked"], 4)

    def test_the_daily_cap_still_holds(self):
        self.settings.daily_send_cap = 2
        for n in range(5):
            self._approved(f"mail{n}", channel="email", score=70)
        _, sender = self._send(limit=50)
        self.assertEqual(sender.call_count, 2)


class TestFollowups(PipelineTestCase):
    def test_followups_are_scheduled_and_cancelled(self):
        job = self._seed_job()
        self.pipeline.score_one(job)
        application = self.pipeline.draft_one(self.pipeline.db.get_job(int(job.id)))
        due = self.pipeline.followups.schedule_for(int(application.id), "2026-01-01T00:00:00+00:00")
        self.assertEqual(len(due), len(self.pipeline.followups.steps))

        self.pipeline.followups.cancel_for(int(application.id))
        pending = self.pipeline.db.scalar(
            "SELECT COUNT(*) FROM followups WHERE status = 'pending'"
        )
        self.assertEqual(pending, 0)

    def test_followup_copy_is_clean_and_offers_an_exit(self):
        job = self._seed_job()
        self.pipeline.score_one(job)
        application = self.pipeline.draft_one(self.pipeline.db.get_job(int(job.id)))
        message = self.pipeline.followups.compose(job, application, 1)
        self.assertNotIn("—", message.body)
        self.assertIn("stop chasing", message.body)


if __name__ == "__main__":
    unittest.main()


class TestRedraftSafety(PipelineTestCase):
    """Rewriting a letter must not undo decisions already made about it."""

    def _drafted(self):
        job = self._seed_job()
        self.pipeline.score_one(job)
        return self.pipeline.draft_one(self.pipeline.db.get_job(int(job.id))), job

    def test_an_approval_survives_a_redraft(self):
        application, job = self._drafted()
        self.pipeline.db.set_application_status(int(application.id), ApplicationStatus.APPROVED)

        self.pipeline.draft_one(self.pipeline.db.get_job(int(job.id)))

        after = self.pipeline.db.get_application(int(application.id))
        self.assertEqual(after.status, ApplicationStatus.APPROVED)

    def test_a_sent_application_is_never_reset(self):
        application, job = self._drafted()
        self.pipeline.db.set_application_status(
            int(application.id), ApplicationStatus.SENT, sent_at="2026-08-23T10:00:00+00:00"
        )

        self.pipeline.draft_one(self.pipeline.db.get_job(int(job.id)))

        after = self.pipeline.db.get_application(int(application.id))
        self.assertEqual(after.status, ApplicationStatus.SENT)
        self.assertTrue(after.sent_at)

    def test_a_plain_draft_can_still_be_rewritten(self):
        application, job = self._drafted()
        self.pipeline.draft_one(self.pipeline.db.get_job(int(job.id)))
        after = self.pipeline.db.get_application(int(application.id))
        self.assertEqual(after.status, ApplicationStatus.DRAFT)
