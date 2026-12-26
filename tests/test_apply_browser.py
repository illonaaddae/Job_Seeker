"""The form filler, in a real Chrome, against local copies of the three forms.

Every request is answered from tests/fixtures or refused, so running these can
never reach a real employer. They are skipped when Playwright is not installed.
"""

import json
import os
import tempfile
import unittest
from functools import partial
from pathlib import Path

from jobseeker.apply import plan_form, question_key
from jobseeker.apply.browser import ApplyBrowser, BrowserMissing, available
from jobseeker.models import Application, Job
from jobseeker.persona import Persona

FORMS = Path("tests/fixtures/forms")
UUID = "a0b46de3-5617-41cc-8623-2be9b6fd6b49"
URLS = {
    "lever": f"https://jobs.lever.co/acme/{UUID}/apply",
    "ashby": f"https://jobs.ashbyhq.com/acme/{UUID}/application",
    "greenhouse": "https://job-boards.greenhouse.io/embed/job_app?for=acme&token=123",
}


@unittest.skipUnless(available()[0], "Playwright is not installed")
class BrowserTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        root = Path(cls.tmp.name)
        cls.cv, cls.letter = root / "My CV.pdf", root / "letter.pdf"
        cls.cv.write_bytes(b"%PDF-1.4")
        cls.letter.write_bytes(b"%PDF-1.4")
        cls.browser = ApplyBrowser(
            profile_dir=root / "profile", receipts_dir=root / "receipts",
            visible=False, prepare=cls.keep_local, outcome_seconds=4,
        )
        cls.window = cls.browser.session()
        try:
            cls.window.__enter__()
        except BrowserMissing as exc:
            if os.environ.get("CI"):
                raise       # skipping there would look like a pass
            raise unittest.SkipTest(str(exc)) from exc
        cls.addClassCleanup(cls.window.__exit__, None, None, None)

    @classmethod
    def keep_local(cls, context):
        context.route("**/*", lambda route: cls.answer(route))

    @classmethod
    def answer(cls, route):
        url = route.request.url
        if url.endswith("/submitted"):
            cls.sent.append(json.loads(route.request.post_data or "{}"))
            return route.fulfill(status=200, body="ok")
        if url.endswith("/thanks"):
            return route.fulfill(content_type="text/html", body="<h1>Application submitted!</h1>")
        if cls.page is not None and route.request.is_navigation_request() and "hcaptcha" not in url:
            status, body = cls.page
            return route.fulfill(status=status, content_type="text/html; charset=utf-8", body=body)
        if "hcaptcha" in url:
            return route.fulfill(content_type="text/html", body="Pick the buses")
        return route.abort()

    def setUp(self):
        type(self).sent = []
        type(self).page = None
        self.persona = Persona.load("data/profile.example.json")
        self.job = Job(title="Engineer", company_name="Acme", source="lever", external_id="1")
        self.app = Application(job_id=1, cv_path=str(self.cv), cover_letter_path=str(self.letter), body="Dear")
        self.saved = {}

    def apply(self, name, *, extra="", status=200, body=None, submit=True, **kwargs):
        html = (FORMS / f"{name}.html").read_text(encoding="utf-8") if body is None else body
        type(self).page = (status, html + extra)
        answers = {question_key(k, "Acme"): v for k, v in self.saved.items()}
        plan = partial(
            plan_form, persona=self.persona, job=self.job, application=self.app,
            saved=lambda key: answers.get(key, ""),
            bank=[{"key": "why", "question": "", "asked_as": ["why do you want to join"], "answer": "Because"}],
        )
        return self.browser.apply(URLS[name], plan, submit=submit, **kwargs)


class TestForms(BrowserTestCase):
    def test_lever(self):
        self.saved = {"Are you authorized to work in the United States?": "No"}
        outcome = self.apply("lever")
        self.assertEqual((outcome.status, outcome.reason, outcome.questions), ("submitted", "", []))
        self.assertEqual(self.sent, [{
            "resume": "My CV.pdf", "name": "Your Name", "email": "you@example.com",
            "phone": "+00 00 000 0000", "location": "Your City, Some Region, Country",
            "selectedLocation": "Your City, Some Region, Country",
            "urls[LinkedIn]": "https://www.linkedin.com/in/yourhandle",
            "c1": "No", "c2": "Careers page",
            "website_url_2": "",      # a trap for robots, left empty
        }])
        self.assertTrue(Path(outcome.screenshot).is_file())
        self.assertIn({"question": "Full name ✱", "answer": "Your Name", "source": "profile"}, outcome.receipt())

    def test_ashby(self):
        self.saved = {"Will you require employer sponsorship for a visa?": "Yes"}
        outcome = self.apply("ashby")
        self.assertEqual((outcome.status, outcome.reason), ("submitted", ""))
        self.assertEqual(self.sent, [{
            "name": "Your Name", "email": "you@example.com", "cv": "My CV.pdf",
            "visa": "Yes", "why": "Because", "oss": "",
        }])

    def test_greenhouse(self):
        self.saved = {"Are you fluent in Dutch?": "No"}
        outcome = self.apply("greenhouse")
        self.assertEqual((outcome.status, outcome.reason), ("submitted", ""))
        self.assertEqual(self.sent, [{
            "first": "Your", "last": "Name", "email": "you@example.com", "phone": "+00 00 000 0000",
            "cv": "My CV.pdf", "letter": "letter.pdf", "country": "Country +00", "q1": "No",
        }])


class TestStopping(BrowserTestCase):
    def test_an_i_agree_box_is_asked_with_the_statement_it_stands_under(self):
        body = (FORMS / "lever.html").read_text(encoding="utf-8")
        boxes = (
            "<div><p>I have never been convicted.</p><label><input type=checkbox name=a1 required> I agree</label></div>"
            "<div><p>Disputes go to arbitration.</p><label><input type=checkbox name=a2 required> I agree</label></div>"
            "<div><label><input type=checkbox name=a3 required> I am over 18 years old</label></div></form>"
        )
        outcome = self.apply("lever", body=body.replace("</form>", boxes, 1), submit=False)
        asked = [q.label for q in outcome.questions if q.kind == "checkbox"]
        self.assertEqual(asked, [
            "I have never been convicted. I agree", "Disputes go to arbitration. I agree",
            "I am over 18 years old",
        ])

    def test_an_unanswered_question_stops_it_and_is_reported(self):
        outcome = self.apply("lever")
        self.assertEqual(outcome.status, "questions")
        self.assertEqual([(q.kind, q.options) for q in outcome.questions], [("radio", ["Yes", "No"])])
        self.assertIn("authorized to work in the United States", outcome.questions[0].label)
        self.assertEqual(self.sent, [])

    def test_a_question_that_appears_later_is_asked_too(self):
        self.saved = {"Are you fluent in Dutch?": "Yes"}
        outcome = self.apply("greenhouse")
        self.assertEqual(outcome.status, "questions")
        self.assertEqual([q.options for q in outcome.questions], [["Fluent", "Native"]])
        self.assertEqual(self.sent, [])

    def test_a_practice_run_types_and_uploads_nothing(self):
        self.saved = {"Will you require employer sponsorship for a visa?": "No"}
        spy = (
            "<script>addEventListener('change',()=>fetch('/submitted',{method:'POST',body:'{}'}),true);"
            "addEventListener('input',()=>fetch('/submitted',{method:'POST',body:'{}'}),true)</script>"
        )
        self.assertEqual(self.apply("ashby", submit=False, extra=spy).status, "ready")
        self.assertEqual(self.sent, [])


class TestHandingOver(BrowserTestCase):
    def test_a_robot_check_is_handed_over(self):
        self.saved = {"Will you require employer sponsorship for a visa?": "No"}
        outcome = self.apply("ashby", extra="<script>window.CHALLENGE=1</script>")
        self.assertEqual(outcome.status, "needs_you")
        self.assertIn("robot check", outcome.reason)

    def test_a_refusal_is_reported_in_the_sites_words(self):
        self.saved = {"Will you require employer sponsorship for a visa?": "No"}
        outcome = self.apply("ashby", extra="<script>window.REFUSE=1</script>")
        self.assertEqual(outcome.status, "needs_you")
        self.assertIn("possible spam", outcome.reason)

    def test_an_incomplete_form_is_caught_before_submit(self):
        self.saved = {"Are you fluent in Dutch?": "No"}
        marks = []
        outcome = self.apply(
            "greenhouse", extra="<script>window.STUCK=1</script>", before_submit=lambda: marks.append(1)
        )
        self.assertEqual((outcome.status, marks), ("needs_you", []))
        self.assertIn("Country", outcome.reason)

    def test_silence_after_submit_is_unclear_never_failed(self):
        self.saved = {"Will you require employer sponsorship for a visa?": "No"}
        marks = []
        outcome = self.apply(
            "ashby", extra="<script>window.SILENT=1</script>", before_submit=lambda: marks.append(1)
        )
        self.assertEqual((outcome.status, marks), ("unclear", [1]), outcome.reason)

    def test_a_company_that_wants_no_automation_is_respected(self):
        self.saved = {"Will you require employer sponsorship for a visa?": "No"}
        outcome = self.apply("ashby", extra="<p>Please do not use AI tools to write your application.</p>")
        self.assertEqual((outcome.status, self.sent), ("needs_you", []))

    def test_a_closed_posting(self):
        self.assertEqual(self.apply("lever", status=404, body="gone").status, "closed")

    def test_a_link_elsewhere_is_never_opened(self):
        outcome = self.browser.apply("https://evil.test/apply", lambda f: None, submit=True)
        self.assertEqual(outcome.status, "needs_you")

    def test_finishing_by_hand_is_noticed(self):
        self.saved = {"Will you require employer sponsorship for a visa?": "No"}
        outcome = self.apply(
            "ashby", submit=False, hand_over_seconds=10,
            extra="<script>setTimeout(()=>document.getElementById('s').click(),5000)</script>",
        )
        self.assertEqual((outcome.status, len(self.sent)), ("submitted", 1))


if __name__ == "__main__":
    unittest.main()
