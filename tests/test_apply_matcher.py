"""What goes in each field, and above all what must never be guessed."""

import tempfile
import unittest
from pathlib import Path

from jobseeker.apply import Field, form_url, plan_form, provider_for, question_key
from jobseeker.apply.matcher import reusable
from jobseeker.apply.sites import greenhouse_form
from jobseeker.models import Application, Job
from jobseeker.persona import Persona

UUID = "a0b46de3-5617-41cc-8623-2be9b6fd6b49"


class MatcherTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        cv = Path(self.tmp.name) / "cv.pdf"
        cv.write_bytes(b"%PDF")
        self.persona = Persona.load("data/profile.example.json")
        self.job = Job(title="Engineer", company_name="Acme", source="ashby", external_id="1")
        self.app = Application(job_id=1, cv_path=str(cv), body="Dear Acme")

    def plan(self, *fields, saved=None, **kwargs):
        answers = {question_key(k, "Acme"): v for k, v in (saved or {}).items()}
        return plan_form(
            list(fields), self.persona, self.job, self.app,
            saved=lambda key: answers.get(key, ""), **kwargs,
        )

    def value(self, *fields, **kwargs):
        fills = self.plan(*fields, **kwargs).fills
        return fills[0].value if fills else None


class TestProfileFacts(MatcherTestCase):
    def test_everyday_labels(self):
        cases = {
            "First Name *": "Your", "Last name": "Name", "Full name\n✱": "Your Name",
            "Email Address": "you@example.com", "LinkedIn Profile": "https://www.linkedin.com/in/yourhandle",
            "GitHub URL": "https://github.com/yourhandle", "Country of Residence": "Country",
            "What is your current country of residence?*": "Country",
            "Current company": "AmaliTech Ghana",
        }
        for label, expected in cases.items():
            with self.subTest(label):
                self.assertEqual(self.value(Field("1", label, "text", True)), expected)

    def test_lookalike_labels_are_asked_not_filled(self):
        for label in (
            "Name of your current manager", "Emergency contact phone", "Referrer's email",
            "Country you wish to relocate to", "Passport Country", "Previous company",
            "What would you improve about our product?", "Company name",
        ):
            with self.subTest(label):
                plan = self.plan(Field("1", label, "text", True), bank=[
                    {"key": "w", "question": "Weakness?", "asked_as": ["improve"], "answer": "x"}
                ])
                self.assertEqual((len(plan.fills), len(plan.questions)), (0, 1))


class TestNeverGuess(MatcherTestCase):
    def test_required_legal_questions_are_asked(self):
        for label in (
            "Are you authorized to work in the United States?",
            "Will you now or in the future require sponsorship?",
            "Have you ever been convicted of a crime?",
            "Are you over the age of 18?",
            "Have you previously worked at Acme?",
        ):
            with self.subTest(label):
                plan = self.plan(Field("1", label, "radio", True, ["Yes", "No"]))
                self.assertFalse(plan.ready)
                self.assertEqual(plan.fills, [])

    def test_optional_unknowns_are_left_blank(self):
        plan = self.plan(Field("1", "Twitter / X profile", "text"))
        self.assertTrue(plan.ready)
        self.assertEqual(len(plan.skipped), 1)

    def test_an_answer_not_among_the_options_is_asked_again(self):
        item = Field("1", "Notice period", "select", True, ["None", "One month"])
        self.assertFalse(self.plan(item, saved={"Notice period": "Two weeks"}).ready)
        self.assertEqual(self.value(item, saved={"Notice period": "one month"}), "One month")

    def test_demographics_are_blank_or_declined(self):
        options = ["Female", "Male", "I prefer not to disclose"]
        self.assertIsNone(self.value(Field("1", "Gender", "select", False, options)))
        self.assertEqual(self.value(Field("1", "Gender", "select", True, options)), options[2])
        self.assertFalse(self.plan(Field("1", "Gender", "select", True, ["Female", "Male"])).ready)

    def test_consent_is_only_given_when_allowed_and_only_to_privacy_notices(self):
        privacy = Field("1", "", "checkbox", True, ["I have read the Privacy Notice"])
        self.assertFalse(self.plan(privacy).ready)
        self.assertTrue(self.plan(privacy, accept_privacy=True).ready)
        confirm = Field("1", "", "checkbox", True, ["I confirm that I have read Acme's privacy policy"])
        self.assertTrue(self.plan(confirm, accept_privacy=True).ready)
        for text in (
            "I certify my answers are accurate and accept the privacy policy",
            "Keep my personal data for future opportunities",
            "I agree to arbitration",
            "I accept the privacy policy and I am a US citizen",
            "I accept the privacy policy and will not require sponsorship",
            "I accept the privacy policy and am at least 18 years old",
            "I accept the privacy policy and the terms",
            "I accept the privacy policy and confirm I am authorised to work in the US",
            "I accept the privacy policy and consent to background screening",
        ):
            with self.subTest(text):
                item = Field("1", "", "checkbox", True, [text])
                self.assertFalse(self.plan(item, accept_privacy=True).ready)

    def test_a_fact_is_not_mistaken_for_declining(self):
        options = ["I identify as a veteran", "No, I don't identify as a veteran", "I don't wish to answer"]
        self.assertEqual(self.value(Field("1", "Veteran status", "select", True, options)), options[2])
        self.assertFalse(self.plan(Field("1", "Veteran status", "select", True, options[:2])).ready)
        for decline in ("Decline to self identify", "Prefer not to say", "I'd rather not say", "I do not want to answer"):
            with self.subTest(decline):
                self.assertEqual(
                    self.value(Field("1", "Gender", "select", True, ["Female", "Male", decline])), decline)

    def test_a_question_asking_two_things_is_asked(self):
        bank = [
            {"key": "a", "question": "", "asked_as": ["why do you want to join"], "answer": "A"},
            {"key": "b", "question": "", "asked_as": ["hard problem"], "answer": "B"},
        ]
        both = Field("1", "Why do you want to join, and what hard problem did you solve?", "textarea", True)
        one = Field("1", "Why do you want to join Acme?", "textarea", True)
        self.assertFalse(self.plan(both, bank=bank).ready)
        self.assertEqual(self.value(one, bank=bank), "A")

    def test_a_missing_cv_stops_the_application(self):
        self.app.cv_path = "/nowhere/cv.pdf"
        self.assertTrue(self.plan(Field("1", "Resume/CV", "file", True)).problems)


class TestReuse(MatcherTestCase):
    def test_company_names_do_not_make_a_new_question(self):
        self.assertEqual(
            question_key("Have you worked at Acme?", "Acme"),
            question_key("Have you worked at Globex? *", "Globex"),
        )

    def test_opposite_questions_stay_apart(self):
        self.assertNotEqual(
            question_key("Do you need a visa?"), question_key("Can you work without a visa?")
        )

    def test_only_general_answers_are_kept(self):
        self.assertTrue(reusable("Are you over 18?", "radio"))
        self.assertTrue(reusable("Have you worked at Acme?", "radio", "Acme"))
        self.assertFalse(reusable("Can you commute to our office?", "radio"))
        self.assertFalse(reusable("Why Acme?", "textarea", "Acme"))
        for follow_up in ("If yes, please explain", "Please specify", "If so, when?", "Explain:", "Details", "Please explain your answer",
                          "Please share details", "Additional details"):
            with self.subTest(follow_up):
                self.assertFalse(reusable(follow_up, "text"))
        for whole in ("When could you start?", "Describe your notice period", "Other languages you speak?"[6:]):
            self.assertTrue(reusable(whole, "text"), whole)

    def test_a_bare_i_agree_is_never_carried_to_another_form(self):
        for label, caption in (
            ("I agree", "I agree"), ("I have no convictions. I agree", "I agree"), ("", "Yes"),
            ("I accept the above statement *", "I accept the above statement *"),
        ):
            with self.subTest(label):
                self.assertFalse(reusable(label, "checkbox", options=[caption]))
        for whole in ("I confirm the above is correct", "I agree to the terms and conditions", "I am over 18"):
            self.assertFalse(reusable(whole, "checkbox", options=[whole]))
        self.assertTrue(reusable("Languages", "checkboxes", options=["English", "French"]))
        self.assertFalse(reusable("", "radio", options=["Yes", "No"]))

    def test_two_bare_i_agree_boxes_go_to_a_person(self):
        twice = [Field(str(n), "I agree", "checkbox", True, ["I agree"]) for n in (1, 2)]
        plan = plan_form(twice, self.persona, self.job, self.app, saved=lambda k: "I agree")
        self.assertEqual((plan.fills, len(plan.problems)), ([], 2))

    def test_the_same_follow_up_twice_goes_to_a_person(self):
        twice = [Field(str(n), "If yes, please explain", "text", True) for n in (1, 2)]
        plan = plan_form(twice, self.persona, self.job, self.app, saved=lambda k: "Because")
        self.assertEqual((plan.fills, len(plan.problems)), ([], 2))

    def test_a_saved_no_is_not_used_for_a_real_past_employer(self):
        self.job.company_name = "AmaliTech Ghana"
        answers = {question_key("Have you worked at Acme?", "Acme"): "No"}
        plan = plan_form(
            [Field("1", "Have you worked at AmaliTech Ghana?", "radio", True, ["Yes", "No"])],
            self.persona, self.job, self.app, saved=lambda k: answers.get(k, ""),
        )
        self.assertFalse(plan.ready)


class TestSites(unittest.TestCase):
    def test_known_forms(self):
        self.assertEqual(form_url(f"https://jobs.lever.co/acme/{UUID}"), f"https://jobs.lever.co/acme/{UUID}/apply")
        self.assertEqual(
            form_url(f"https://jobs.ashbyhq.com/acme/{UUID}?utm=1"),
            f"https://jobs.ashbyhq.com/acme/{UUID}/application",
        )
        embed = greenhouse_form("acme", "123")
        self.assertEqual(form_url(embed), embed)

    def test_everything_else_is_refused(self):
        for url in (
            "https://careers.acme.com/jobs?gh_jid=1", "http://jobs.lever.co/a/b",
            "https://jobs.lever.co.evil.test/a/b", "https://jobs.lever.co@evil.test/a",
            "https://user:pw@jobs.lever.co/a", "https://jobs.lever.co:8443/a", "javascript:alert(1)",
            "https://www.linkedin.com/jobs/1", "https://[bad", "",
        ):
            with self.subTest(url):
                self.assertEqual((provider_for(url), form_url(url)), ("", ""))

    def test_a_board_name_cannot_smuggle_in_an_address(self):
        self.assertEqual(greenhouse_form("a&token=9", "1"), "")


if __name__ == "__main__":
    unittest.main()
