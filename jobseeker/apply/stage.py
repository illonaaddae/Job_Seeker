"""The apply stage: approved applications that go through a company's own form.

Order of events for one application:

    guardrails  ->  read the form  ->  every question answered?  ->  fill
    ->  claim it in the database  ->  press submit  ->  wait for confirmation

The claim is written before the button is pressed. If anything dies after that,
the application is left "submitting", which is later shown as unclear and never
tried again. Applying twice is worse than one application needing a look.
"""

from __future__ import annotations

import json
import random
import time
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..db import EVERY
from ..llm import answers as answer_bank
from ..models import Application, ApplicationStatus, Channel, Event, FormState, Job, JobStatus, utcnow
from ..util import log
from .browser import ApplyBrowser, BrowserMissing, Outcome, SendRefused, available
from .matcher import Field, Plan, _usable, belongs_here, plan_form, question_key, reusable, tidy
from .sites import form_url

if TYPE_CHECKING:
    from ..pipeline import Pipeline, StageResult

MAX_TRIES = 3
STUCK_AFTER = timedelta(minutes=10)
FINISH_SECONDS = 15 * 60


def stuck_before() -> str:
    """Anything still being sent since before this moment was cut off."""
    return (datetime.now(timezone.utc) - STUCK_AFTER).isoformat(timespec="seconds")


def midnight() -> str:
    now = datetime.now(timezone.utc)
    return now.replace(hour=0, minute=0, second=0, microsecond=0).isoformat(timespec="seconds")


class ApplyStage:
    def __init__(
        self, pipeline: "Pipeline", browser: Callable[[], ApplyBrowser] | None = None
    ) -> None:
        self.pipeline = pipeline
        self.db = pipeline.db
        self.browser = browser or (
            lambda: ApplyBrowser(receipts_dir=pipeline.settings.receipts_dir)
        )
        self._claimed: set[int] = set()     # those this run pressed submit on

    # ----------------------------------------------------------- the main run

    def run(self, limit: int | None = None, *, dry_run: bool = True) -> "StageResult":
        """Submit what is ready. A dry run only reads the forms for questions."""
        from ..pipeline import StageResult

        result = StageResult("apply")
        rules = self.pipeline.autopilot
        self.db.recover_stuck(stuck_before())

        if not dry_run:
            refusal = self.refusal()
            if refusal:
                result.messages.append(refusal)
                result.counts = {"submitted": 0}
                return result
        used = self.db.used_since(midnight())
        room = max(0, rules.daily_limit - used)
        slots = min(limit or rules.daily_limit, rules.daily_limit if dry_run else room)
        if slots <= 0:
            result.messages.append(f"daily limit reached: {rules.daily_limit} sent today")
            result.counts = {"submitted": 0}
            return result

        queue = self._queue(result)
        if not queue:
            result.counts = {"submitted": 0, "needs_you": len(result.items)}
            return result

        tally: dict[str, int] = {}
        try:
            with self.browser().session() as browser:
                for index, (application, job) in enumerate(queue):
                    done = tally.get("ready", 0) if dry_run else self.db.used_since(midnight()) - used
                    if done >= slots:
                        break
                    stop = "" if dry_run else self.refusal()
                    if stop:
                        result.messages.append(f"{stop}, so the rest are waiting")
                        break
                    # An earlier one in this batch may be the same company.
                    if self._guardrail(application, job):
                        continue
                    outcome = self._one(browser, application, job, submit=not dry_run)
                    item = self._settle(application, job, outcome, dry_run)
                    tally[item["status"]] = tally.get(item["status"], 0) + 1
                    result.items.append(item)
                    if outcome.status == "submitted" and index < len(queue) - 1:
                        self._pause()
        except BrowserMissing as exc:
            result.messages.append(str(exc))

        result.counts = {
            "submitted": tally.get("submitted", 0),
            "questions": tally.get("questions", 0),
            "needs_you": tally.get("needs_you", 0) + tally.get("unclear", 0),
            **{k: v for k, v in tally.items() if k in {"ready", "closed", "failed"}},
        }
        return result

    def finish(self, app_id: int, *, not_received: bool = False) -> "StageResult":
        """Open one form, filled in, for the applicant to check and submit."""
        from ..pipeline import StageResult

        result = StageResult("finish")
        application = self.db.get_application(app_id)
        job = self.db.get_job(application.job_id) if application else None
        if not application or not job:
            result.messages.append("that application was not found")
            return result
        if application.status != ApplicationStatus.APPROVED:
            result.messages.append(f"this application is already '{application.status}'")
            return result
        if application.form_state in {FormState.SUBMITTING, FormState.UNCLEAR}:
            result.messages.append("this may already have arrived. Say whether it did first")
            return result
        if application.pressed_at and not not_received:
            result.messages.append(
                "submit was pressed on this before. Check that they did not get it, then add --not-received"
            )
            return result
        # Only the applicant knows whether they pressed submit in that window, so
        # it counts as unclear until a confirmation is seen, even after a crash.
        # That also keeps every other run away from it.
        if not self.db.move_application(
            app_id, (application.status, application.form_state), ApplicationStatus.APPROVED,
            form_state=FormState.UNCLEAR, form_note="it is open in Chrome for you to finish",
            pressed_at=utcnow(),
        ):
            result.messages.append("this application changed a moment ago, so nothing was opened")
            return result
        note, pressed_at = application.form_note, application.pressed_at
        application.form_state = FormState.UNCLEAR
        try:
            browser = self.browser()
            browser.visible = True
            with browser.session() as window:
                outcome = self._one(window, application, job, submit=False, wait=FINISH_SECONDS)
        except BrowserMissing as exc:
            self.db.move_application(
                app_id, (ApplicationStatus.APPROVED, FormState.UNCLEAR), ApplicationStatus.APPROVED,
                form_state=FormState.NEEDS_YOU, form_note=note or str(exc), pressed_at=pressed_at,
            )
            result.messages.append(str(exc))
            return result
        if outcome.status in {"failed", "questions", "ready"}:
            outcome.status = "needs_you"
        item = self._settle(application, job, outcome, False)
        if item["status"] == "needs_you":
            # It never got as far as the applicant, so nothing was pressed.
            self.db.move_application(
                app_id, (ApplicationStatus.APPROVED, FormState.NEEDS_YOU),
                ApplicationStatus.APPROVED, pressed_at=pressed_at,
            )
        result.items.append(item)
        result.counts = {"submitted": int(outcome.status == "submitted")}
        return result

    # -------------------------------------------------------------- the rules

    def refusal(self) -> str:
        """Why nothing may be submitted at all, or an empty string."""
        rules = self.pipeline.autopilot
        if not self.pipeline.mailer.send_enabled():
            return "SEND_ENABLED is not true in the .env file, so nothing is submitted"
        if rules.paused:
            return "autopilot is paused"
        if not rules.apply_online:
            return "applying through company forms is switched off on the Autopilot page"
        return available()[1]

    def _guardrail(self, application: Application, job: Job) -> str:
        settings = self.pipeline.settings
        if job.score < settings.min_score_to_send:
            return f"score {job.score:.0f} is below your limit of {settings.min_score_to_send:.0f}"
        if application.company_id and self.db.has_contacted_company(
            int(application.company_id), settings.per_company_cooldown_days,
            besides=int(application.id or 0),
        ):
            return f"you applied to this company in the last {settings.per_company_cooldown_days} days"
        return ""

    def _queue(self, result: "StageResult") -> list[tuple[Application, Job]]:
        ready: list[tuple[Application, Job]] = []
        for application in self.db.list_applications(
            status=ApplicationStatus.APPROVED, channel=Channel.PORTAL, limit=EVERY
        ):
            if application.form_state != FormState.READY:
                continue
            job = self.db.get_job(application.job_id)
            if not job or self._guardrail(application, job):
                continue
            if not form_url(job.apply_url or job.url):
                outcome = Outcome("needs_you", "this form is on a site JobSeeker does not fill in yet")
                result.items.append(self._settle(application, job, outcome, False))
                continue
            ready.append((application, job))
        return sorted(ready, key=lambda pair: pair[1].score, reverse=True)

    # -------------------------------------------------------- one application

    def _one(
        self, browser: ApplyBrowser, application: Application, job: Job, *, submit: bool, wait: float = 0
    ) -> Outcome:
        app_id = int(application.id or 0)
        persona, rules = self.pipeline.persona, self.pipeline.autopilot
        bank = answer_bank.build(persona, job, tailor=False)
        written: dict[str, str] = {}

        def plan(fields: list[Field]) -> Plan:
            made = plan_form(
                fields, persona, job, application,
                saved=lambda key: self.db.saved_answer(app_id, key),
                bank=bank, accept_privacy=rules.accept_privacy,
            )
            if (submit or wait) and made.ready:
                for fill in made.fills:
                    if fill.source.startswith("bank:") and fill.field.kind == "textarea":
                        key = fill.source.partition(":")[2]
                        if key not in written:
                            written[key] = answer_bank.tailor_one(
                                persona, job, key, tidy(fill.field.label), fill.value
                            )
                        fill.value = written[key]
            return made

        def claim() -> None:
            # Filling a form takes a while, so everything is asked again here.
            stop = self.refusal()
            if stop:
                raise SendRefused(stop)
            if not self.db.claim_application(
                app_id, midnight(), self.pipeline.autopilot.daily_limit,
                self.pipeline.settings.per_company_cooldown_days,
            ):
                raise SendRefused("it changed while the form was being filled in, or a limit was reached")
            self._claimed.add(app_id)

        log.info(f"{job.title} at {job.company_name}")
        return browser.apply(
            job.apply_url or job.url, plan,
            submit=submit, before_submit=claim, name=str(app_id), hand_over_seconds=wait,
        )

    def _settle(
        self, application: Application, job: Job, outcome: Outcome, dry_run: bool
    ) -> dict[str, Any]:
        """Write down how it went and what, if anything, the applicant must do."""
        app_id = int(application.id or 0)
        status, note = outcome.status, outcome.reason
        item = {
            "application_id": app_id, "job_id": job.id, "company": job.company_name,
            "title": job.title, "status": status, "reason": note,
        }
        if status == "refused":
            return item

        if status == "questions":
            status, note = self._ask(app_id, job, outcome.questions)

        extra: dict[str, Any] = {"form_note": note}
        if outcome.fills and status != "ready":
            extra["form_receipt"] = json.dumps(outcome.receipt())
        if outcome.screenshot:
            extra["form_shot"] = outcome.screenshot

        app_status: str = ApplicationStatus.APPROVED
        if status == "submitted":
            app_status = ApplicationStatus.SENT
            extra |= {"form_state": FormState.SUBMITTED, "sent_at": utcnow(), "form_note": ""}
        elif status in {"questions", "needs_you", "unclear"}:
            extra["form_state"] = FormState(status)
        elif status == "closed":
            app_status = ApplicationStatus.WITHDRAWN
            extra["form_state"] = FormState.READY
        elif status == "failed":
            tries = application.form_tries + 1
            extra |= {"form_tries": tries, "form_state": FormState.READY}
            if tries >= MAX_TRIES:
                extra |= {"form_state": FormState.NEEDS_YOU, "form_note": f"{note} ({tries} tries)"}
        else:       # ready, from a dry run
            extra["form_state"] = FormState.READY

        seen = FormState.SUBMITTING if app_id in self._claimed else application.form_state
        moved = self.db.move_application(
            app_id, (ApplicationStatus.APPROVED, seen), app_status, **extra
        )
        if not moved and status == "submitted" and not (
            (now := self.db.get_application(app_id)) and now.sent_at
        ):
            # It did arrive, whatever was decided about it in the meantime.
            self.db.set_application_status(app_id, app_status, **extra)
            moved = True
        if not moved:
            return {**item, "status": "refused", "reason": "it was changed while the form was open"}
        if status == "submitted":
            self.db.set_job_status(int(job.id or 0), JobStatus.APPLIED)
        elif status == "closed":
            self.db.set_job_status(int(job.id or 0), JobStatus.EXPIRED)

        self.db.log_event(
            Event(
                type=f"form_{status}",
                message=f"{job.title} at {job.company_name}" + (f": {note}" if note else ""),
                job_id=job.id,
                application_id=app_id,
                payload={"practice": dry_run},
            )
        )
        return {**item, "status": status, "reason": note}

    def _ask(self, app_id: int, job: Job, questions: list[Field]) -> tuple[str, str]:
        documents = [tidy(q.label) or "another file" for q in questions if q.kind == "file"]
        if documents:
            return "needs_you", f"the form wants a document: {', '.join(documents)}"
        for item in questions:
            label = tidy(item.label) or "An unlabelled question"
            is_new = self.db.ask(
                app_id, question_key(item.label, job.company_name), label, item.kind, item.options
            )
            if not is_new:
                # Asking the same thing again would go round in circles.
                return "needs_you", f"your answer to \"{label[:120]}\" could not be entered"
        count = len(questions)
        return "questions", f"{count} question{'' if count == 1 else 's'} to answer"

    @staticmethod
    def _pause() -> None:
        time.sleep(random.randint(20, 45))

    # ---------------------------------------------------------------- answers

    def answer(self, question_id: int, answer: str, reuse: bool) -> dict[str, Any]:
        """Save an answer and release every application that was waiting on it."""
        question = self.db.form_question(question_id)
        if not question:
            raise ValueError("that question no longer exists")
        value = answer.strip()
        item = Field("", question["label"], question["kind"], True, question["options"])
        if item.kind == "checkbox" and value and not item.options:
            item.options = [question["label"]]
        fitted = _usable(item, value)
        if not fitted:
            raise ValueError(
                "choose one of the options" if question["options"] else "that answer does not fit this question"
            )
        if len(fitted) > 5000:
            raise ValueError("that answer is too long")
        reuse = reuse and not belongs_here(question["label"], question["kind"], question["options"])
        self.db.save_answer(question_id, fitted, reuse)

        released = 0
        for app_id in {question["application_id"], *(
            q["application_id"] for q in self.db.open_questions(key=question["key"])
        )}:
            released += self._release(app_id)
        return {"released": released, "answer": fitted}

    def _release(self, app_id: int) -> int:
        """Put an application back in the queue once nothing is unanswered."""
        for q in self.db.open_questions(app_id=app_id):
            item = Field("", q["label"], q["kind"], True, q["options"])
            if not _usable(item, self.db.saved_answer(app_id, q["key"])):
                return 0
        cur = self.db.conn.execute(
            "UPDATE applications SET form_state = '', form_note = '' WHERE id = ? AND form_state = 'questions'",
            (app_id,),
        )
        return cur.rowcount

    def questions(self) -> list[dict[str, Any]]:
        """Open questions, the same one asked by several companies shown once."""
        grouped: dict[tuple[str, tuple[str, ...]], dict[str, Any]] = {}
        for q in self.db.open_questions():
            if _usable(
                Field("", q["label"], q["kind"], True, q["options"]),
                self.db.saved_answer(q["application_id"], q["key"]),
            ):
                continue
            company = q["company_name"]
            keep = reusable(q["label"], q["kind"], company, q["options"])
            group = (q["key"], tuple(q["options"])) if keep else (str(q["id"]), ())
            entry = grouped.setdefault(group, {
                "id": q["id"], "label": q["label"], "kind": q["kind"], "options": q["options"],
                "reusable": keep, "for": [],
            })
            entry["for"].append({"company": company, "title": q["title"], "job_id": q["job_id"]})
        return list(grouped.values())

    def receipt_path(self, app_id: int) -> Path | None:
        application = self.db.get_application(app_id)
        path = Path(application.form_shot) if application and application.form_shot else None
        return path if path and path.is_file() else None
