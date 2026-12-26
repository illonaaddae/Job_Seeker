"""Filling and submitting an application form in Chrome.

Uses the Chrome already installed on this computer, in a profile of its own, so
it never touches the applicant's tabs, passwords or signed in accounts.
Playwright drives it and is the project's only optional dependency:

    python3 -m venv .venv && .venv/bin/pip install -r requirements-apply.txt

What it will not do: solve or dodge a robot check, disguise that it is
automated, open a site outside the allow list, or press submit twice.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..util import env, log
from .matcher import Field, Fill, Plan, _norm, pick_option
from .sites import form_url, is_allowed, provider_for

FORM_JS = (Path(__file__).parent / "form.js").read_text(encoding="utf-8")
LOAD_TIMEOUT = 30_000
FIELD_TIMEOUT = 8_000
OUTCOME_SECONDS = 45
MAX_OPTIONS = 400


class BrowserMissing(RuntimeError):
    """Playwright or Chrome is not installed."""


class SendRefused(RuntimeError):
    """Raised just before submit when this application may not go out now."""


@dataclass(slots=True)
class Outcome:
    """How one attempt ended.

    submitted   the site confirmed it
    ready       every question has an answer. Nothing was typed or uploaded
    questions   required fields nobody has answered yet
    needs_you   a person has to take over, `reason` says why
    closed      the posting is gone
    unclear     submit was pressed and the site never said what happened. This
                is never retried: the company may already have it.
    failed      nothing was submitted, trying again is safe
    refused     it was not allowed to go out at the last moment. Nothing was
                submitted, and what the database says about it stands.
    """

    status: str
    reason: str = ""
    fills: list[Fill] = field(default_factory=list)
    questions: list[Field] = field(default_factory=list)
    screenshot: str = ""

    def receipt(self) -> list[dict[str, str]]:
        """What was put in the form, for the applicant's own records."""
        return [
            {
                "question": f.field.label or f.field.name,
                "answer": Path(f.value).name if f.field.kind == "file" else f.value,
                "source": f.source,
            }
            for f in self.fills
        ]


def available() -> tuple[bool, str]:
    try:
        import playwright.sync_api  # noqa: F401
    except ImportError:
        return False, (
            "Playwright is not installed: python3 -m venv .venv && .venv/bin/pip install -r requirements-apply.txt"
        )
    return True, ""


_CONFIRMED = re.compile(
    r"(thank(s| you) for (applying|your (application|interest|submission))"
    r"|application (has been |was )?(successfully )?(submitted|received|sent)"
    r"|(we have|we've|we’ve) received your application)", re.I,
)
_CONFIRMED_URL = re.compile(r"/(thanks|confirmation)/?($|\?)", re.I)
_CLOSED = re.compile(
    r"(no longer (accepting|open|available|active)|(job|position|posting|page) (is |was )?not found"
    r"|has been (filled|closed)|couldn.t find (that|this|the) (job|page|posting))", re.I,
)
_NO_ROBOTS = re.compile(
    r"((?<!we )(do not|don.t|refrain from|avoid|without|prohibit\w*|not (accept|consider|allow)\w*)\b[^.]{0,70}"
    r"\b(AI|artificial intelligence|automat\w+|bots?|LLMs?|ChatGPT)\b[^.]{0,60}"
    r"\b(appl\w+|submit\w*|submission\w*|answer\w*|respon\w+|form)\b)", re.I,
)
_EMAIL_CODE = re.compile(r"(security|verification) code[^.]{0,80}\b(sent|email)", re.I)
_CHALLENGE = re.compile(r"(recaptcha|hcaptcha|challenges\.cloudflare|arkoselabs|funcaptcha)", re.I)


def challenge_on_screen(page: Any) -> bool:
    """A robot check a person can see. The silent kind has nothing to click."""
    for frame in page.locator("iframe").all():
        try:
            src = frame.get_attribute("src", timeout=500) or ""
            if not _CHALLENGE.search(src) or "size=invisible" in src or not frame.is_visible():
                continue
            box = frame.bounding_box()
        except Exception:  # noqa: BLE001 - frames come and go while we look
            continue
        if box and box["width"] >= 200 and box["height"] >= 60 and box["x"] >= 0 and box["y"] >= 0:
            return True
    return False


class ApplyBrowser:
    """One Chrome window, reused for a batch of applications."""

    def __init__(
        self,
        *,
        profile_dir: str | Path | None = None,
        receipts_dir: str | Path = "generated/receipts",
        visible: bool | None = None,
        prepare: Callable[[Any], None] | None = None,
        outcome_seconds: float = OUTCOME_SECONDS,
    ) -> None:
        self.profile_dir = Path(
            profile_dir or env.get("APPLY_PROFILE_DIR", "generated/browser") or "generated/browser"
        )
        self.receipts_dir = Path(receipts_dir)
        self.visible = env.get_bool("APPLY_BROWSER_VISIBLE", True) if visible is None else visible
        self.prepare = prepare      # tests use this to keep every request local
        self.outcome_seconds = outcome_seconds
        self._context: Any = None

    @contextmanager
    def session(self) -> Iterator["ApplyBrowser"]:
        ok, why = available()
        if not ok:
            raise BrowserMissing(why)
        from playwright.sync_api import Error, sync_playwright

        self.profile_dir.mkdir(parents=True, exist_ok=True)
        self.profile_dir.chmod(0o700)
        with sync_playwright() as driver:
            try:
                self._context = driver.chromium.launch_persistent_context(
                    str(self.profile_dir),
                    channel=env.get("APPLY_BROWSER", "chrome") or "chrome",
                    headless=not self.visible,
                    accept_downloads=False,
                    viewport={"width": 1280, "height": 900},
                )
            except Error as exc:
                raise BrowserMissing(
                    f"Chrome could not be opened: {str(exc).splitlines()[0]}"
                ) from exc
            try:
                if self.prepare:
                    self.prepare(self._context)
                yield self
            finally:
                self._context.close()
                self._context = None

    # ------------------------------------------------------------------ steps

    def apply(
        self,
        url: str,
        plan: Callable[[list[Field]], Plan],
        *,
        submit: bool,
        before_submit: Callable[[], None] = lambda: None,
        name: str = "application",
        hand_over_seconds: float = 0,
    ) -> Outcome:
        """Fill in and submit one form.

        `submit=False` only reads it. Nothing is typed and no file is attached,
        because some of these sites take a CV the moment it is chosen.

        `before_submit` runs just before the button is pressed, so a crash after
        that moment is recorded as "may have been sent" rather than forgotten.
        With `hand_over_seconds` the filled form stays open for the applicant to
        finish, and the confirmation page is still noticed.
        """
        target = form_url(url)
        if not target:
            return Outcome("needs_you", "this form is on a site JobSeeker does not fill in yet")
        page = self._context.new_page()
        page.set_default_timeout(FIELD_TIMEOUT)
        pressed = False

        def press() -> None:
            nonlocal pressed
            before_submit()
            pressed = True

        try:
            outcome = self._run(page, target, plan, submit, press, hand_over_seconds)
        except SendRefused as exc:
            outcome = Outcome("refused", str(exc))
        except Exception as exc:  # noqa: BLE001 - one form must not end the batch
            detail = str(exc).splitlines()[0][:200] if str(exc) else type(exc).__name__
            outcome = (
                Outcome("unclear", f"the browser stopped after submit was pressed: {detail}")
                if pressed
                else Outcome("failed", f"the form could not be completed: {detail}")
            )
        if not page.is_closed():
            outcome.screenshot = self._photograph(page, name)
            page.close()
        return outcome

    def _run(
        self,
        page: Any,
        target: str,
        plan: Callable[[list[Field]], Plan],
        submit: bool,
        before_submit: Callable[[], None],
        hand_over: float,
    ) -> Outcome:
        response = page.goto(target, wait_until="domcontentloaded", timeout=LOAD_TIMEOUT)
        if response and response.status in (404, 410):
            return Outcome("closed", "the company has taken this job down")
        try:
            page.wait_for_selector("input[type=file], input[type=email]", state="attached", timeout=15_000)
        except Exception:  # noqa: BLE001 - no form is an answer, not a crash
            text = self._text(page)
            if _CLOSED.search(text):
                return Outcome("closed", "the posting is no longer open")
            if challenge_on_screen(page):
                return self._hand_over(page, "the site is showing a robot check", [], hand_over)
            return Outcome("failed", "the application form did not load")
        if not is_allowed(page.url):
            return Outcome("needs_you", "this company's form is on its own website")
        page.wait_for_timeout(600)      # these pages attach their behaviour late

        asked_for_people = _NO_ROBOTS.search(self._text(page))
        if asked_for_people and not hand_over:
            return Outcome(
                "needs_you",
                "the company asks for no AI or automated applications: "
                f"\"{asked_for_people.group(0)[:140].strip()}\"",
            )

        decided = plan(self._read(page))
        if decided.problems:
            return Outcome("needs_you", "; ".join(decided.problems), decided.fills)

        if not submit and not hand_over:
            if decided.questions:
                return Outcome("questions", "", [], decided.questions)
            return Outcome("ready", "", decided.fills)

        missed = self._fill_all(page, decided.fills)
        questions = decided.questions + [f.field for f in missed if f.field.required]
        fills = [f for f in decided.fills if f not in missed]

        # Answers can reveal more questions, so look again.
        if not questions:
            known = {(f.label, f.name) for f in (x.field for x in decided.fills)}
            known |= {(f.label, f.name) for f in decided.skipped}
            again = plan([f for f in self._read(page) if (f.label, f.name) not in known])
            missed = self._fill_all(page, again.fills)
            questions = again.questions + [f.field for f in missed if f.field.required]
            fills += [f for f in again.fills if f not in missed]

        if questions and not hand_over:
            return Outcome("questions", "", fills, questions)
        if hand_over:
            left = f"{len(questions)} left for you, then press submit" if questions else "check it and press submit"
            return self._hand_over(page, left, fills, hand_over)
        if challenge_on_screen(page):
            return Outcome("needs_you", "the site is showing a robot check", fills)

        button = self._submit_button(page)
        if button is None:
            return Outcome("needs_you", "the submit button could not be found", fills)
        # The browser refuses to send an incomplete form without telling the page,
        # which from here would look like silence. Nothing has been sent yet, so
        # this is the moment to notice.
        incomplete = self._incomplete(page)
        if incomplete:
            return Outcome("needs_you", f"the form is still incomplete: {incomplete}", fills)
        already = set(self._alerts(page))
        before_submit()
        button.click()
        return self._after_submit(page, fills, already)

    def _after_submit(self, page: Any, fills: list[Fill], already: set[str]) -> Outcome:
        deadline = time.monotonic() + self.outcome_seconds
        while time.monotonic() < deadline:
            page.wait_for_timeout(500)
            if self._confirmed(page):
                return Outcome("submitted", "", fills)
            if challenge_on_screen(page):
                return Outcome("needs_you", "the site showed a robot check instead of accepting it", fills)
            if _EMAIL_CODE.search(self._text(page)):
                return Outcome("needs_you", "the site emailed you a code to enter", fills)
            refusals = [a for a in self._alerts(page) if a not in already]
            if refusals:
                return Outcome(
                    "needs_you", f"the form was not accepted: {refusals[0][:200]}", fills
                )
        return Outcome("unclear", "the site never confirmed that it arrived", fills)

    def _hand_over(self, page: Any, reason: str, fills: list[Fill], seconds: float) -> Outcome:
        """Leave the window open for a person, and notice if they submit."""
        if not seconds:
            return Outcome("needs_you", reason, fills)
        log.info(f"over to you in the Chrome window: {reason}")
        page.bring_to_front()
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline and not page.is_closed():
            try:
                page.wait_for_timeout(700)
                if self._confirmed(page):
                    return Outcome("submitted", "you pressed submit", fills)
            except Exception:  # noqa: BLE001 - the window was closed mid look
                break
        # They may have pressed submit and closed the window at once.
        return Outcome("unclear", "it was open in Chrome for you, and no confirmation was seen", fills)

    # ---------------------------------------------------------------- reading

    @staticmethod
    def _text(page: Any) -> str:
        return page.evaluate("() => document.body ? document.body.innerText.slice(0, 60000) : ''")

    def _read(self, page: Any) -> list[Field]:
        fields = [Field(**raw) for raw in page.evaluate(FORM_JS)]
        for item in fields:
            if item.kind == "combobox":
                item.options = self._combobox_options(page, item)
        return fields

    def _combobox_options(self, page: Any, item: Field) -> list[str]:
        """Open a dropdown to see its choices. Search boxes have none until typed in."""
        box = self._at(page, item.ref)
        if box.get_attribute("role") != "combobox":
            return []
        try:
            box.click()
            page.wait_for_timeout(150)
            options = self._listbox(page, box).all_inner_texts()[:MAX_OPTIONS]
            page.keyboard.press("Escape")
        except Exception:  # noqa: BLE001 - unreadable choices mean the question gets asked
            return []
        cleaned = [" ".join(o.split()) for o in options if o.strip()]
        # A phone country list reads "Ghana +233". The code is decoration.
        if cleaned and all(re.search(r"\s\(?\+\d[\d ()-]*$", o) for o in cleaned):
            cleaned = [re.sub(r"\s\(?\+\d[\d ()-]*$", "", o) for o in cleaned]
        return cleaned

    @staticmethod
    def _at(page: Any, ref: str) -> Any:
        return page.locator(f'[data-js-ref="{ref}"]')

    @staticmethod
    def _listbox(page: Any, box: Any) -> Any:
        listed = box.get_attribute("aria-controls") or box.get_attribute("aria-owns")
        if listed and re.fullmatch(r"[\w:.-]+", listed):
            return page.locator(f'[id="{listed}"] [role=option]')
        return page.locator("[role=option]:visible")

    # ---------------------------------------------------------------- filling

    def _fill_all(self, page: Any, fills: list[Fill]) -> list[Fill]:
        """Fill every field, documents first. Returns the ones that did not take.

        Documents go first because these sites read the CV and fill in fields
        from it, and what we were told to write has to be what stays.
        """
        ordered = sorted(fills, key=lambda f: f.field.kind != "file")
        missed: list[Fill] = []
        for item in ordered:
            try:
                took = self._fill_one(page, item)
            except Exception as exc:  # noqa: BLE001 - reported as unanswered instead
                log.dim(f"could not fill '{item.field.label}': {str(exc).splitlines()[0][:120]}")
                took = False
            if not took:
                missed.append(item)
            if item.field.kind == "file":
                page.wait_for_timeout(1500)
        return missed

    def _fill_one(self, page: Any, item: Fill) -> bool:
        kind, value, ref = item.field.kind, item.value, item.field.ref
        if kind == "file":
            box = self._at(page, ref)
            box.set_input_files(value)
            # Some sites swap the input out once the file is taken.
            return box.count() == 0 or box.evaluate("e => e.files.length") > 0 or (
                Path(value).name in self._text(page)
            )
        if kind in {"radio", "checkbox", "checkboxes"}:
            wanted = {_norm(v) for v in value.split("\n")}
            hits = 0
            for one, option in zip(ref.split(","), item.field.options, strict=True):
                if _norm(option) in wanted:
                    self._at(page, one).check(force=True)
                    hits += self._at(page, one).is_checked()
            return hits == len(wanted)
        if kind == "buttons":
            buttons = self._at(page, ref).locator("button")
            for index, option in enumerate(item.field.options):
                if _norm(option) == _norm(value):
                    buttons.nth(index).click()
                    return True
            return False
        if kind == "select":
            self._at(page, ref).select_option(label=pick_option(value, item.field.options))
            return True
        if kind == "combobox":
            return self._choose(page, item)
        box = self._at(page, ref)
        box.fill(value)
        digits = re.sub(r"\D", "", value)
        held = box.input_value()
        # Phone boxes reformat as you type, so compare what matters.
        return re.sub(r"\D", "", held)[-7:] == digits[-7:] if kind == "tel" else held.strip() == value.strip()

    def _choose(self, page: Any, item: Fill) -> bool:
        """Pick from a dropdown that is drawn by the page."""
        box = self._at(page, item.field.ref)
        box.click()
        plain = box.get_attribute("role") != "combobox"
        wanted = _norm(item.value)
        # Searching by the first part finds "Accra, Greater Accra Region, Ghana"
        # from "Accra, Ghana", which the whole phrase would not.
        parts = [_norm(p) for p in item.value.split(",")]
        box.press_sequentially(item.value.split(",")[0] if not item.field.options else item.value, delay=25)
        choices = page.locator(".dropdown-results > *") if plain else self._listbox(page, box)
        deadline = time.monotonic() + 6
        while time.monotonic() < deadline:
            page.wait_for_timeout(250)
            texts = [_norm(t) for t in choices.all_inner_texts()]
            match = next((i for i, t in enumerate(texts) if t == wanted), None)
            if match is None and item.field.options:
                match = next((i for i, t in enumerate(texts) if re.sub(r" \+[\d ]+$", "", t) == wanted), None)
            if match is None and not item.field.options:
                match = next(
                    (i for i, t in enumerate(texts) if t.startswith(parts[0]) and all(p in t for p in parts)),
                    None,
                )
            if match is not None:
                choices.nth(match).click()
                return True
        box.fill("")
        page.keyboard.press("Escape")
        return False

    # ------------------------------------------------------------- submitting

    @staticmethod
    def _submit_button(page: Any) -> Any | None:
        named = page.get_by_role(
            "button", name=re.compile(r"^\s*(submit|submit (your )?application|send application|apply)\s*$", re.I)
        )
        visible = [b for b in named.all() if b.is_visible() and b.is_enabled()]
        # Greenhouse has an "Apply" button that only scrolls down to the form.
        exact = [b for b in visible if re.search(r"submit|send", b.inner_text() or b.input_value() or "", re.I)]
        return exact[0] if len(exact) == 1 else None

    def _confirmed(self, page: Any) -> bool:
        if _CONFIRMED_URL.search(page.url) and provider_for(page.url):
            return True
        # The same words can sit in the small print, so the form must be gone too.
        return bool(_CONFIRMED.search(self._text(page))) and self._submit_button(page) is None and (
            page.locator("input[type=email]:visible").count() == 0
        )

    @staticmethod
    def _incomplete(page: Any) -> str:
        return page.evaluate(
            """() => {
                 for (const form of document.forms) {
                   if (form.noValidate) continue;
                   for (const el of form.elements) {
                     if (el.willValidate && !el.checkValidity()) {
                       const box = el.closest('fieldset,li,div:has(label)') || form;
                       const label = (el.labels && el.labels[0]) || box.querySelector('label');
                       return (label ? label.innerText : el.name || 'a field')
                         .replace(/\\s+/g, ' ').trim().slice(0, 120) || 'a field';
                     }
                   }
                 }
                 return '';
               }"""
        )

    @staticmethod
    def _alerts(page: Any) -> list[str]:
        """Errors the page is showing next to a field or above the form."""
        return page.evaluate(
            """() => [...document.querySelectorAll(
                 '[role=alert],[class*=error]:not(input):not(form),[class*=Error]:not(input):not(form)')]
               .filter(e => e.getClientRects().length && getComputedStyle(e).visibility !== 'hidden')
               .map(e => e.innerText.replace(/\\s+/g, ' ').trim())
               .filter(t => t.length > 3 && t.length < 400)"""
        )

    def _photograph(self, page: Any, name: str) -> str:
        """Keep a picture of how the form looked at the end."""
        self.receipts_dir.mkdir(parents=True, exist_ok=True)
        path = self.receipts_dir / f"{re.sub(r'[^a-zA-Z0-9_-]', '-', name)}.png"
        try:
            page.screenshot(path=str(path), full_page=True, timeout=10_000)
            path.chmod(0o600)
        except Exception as exc:  # noqa: BLE001 - a missing picture is not a failed application
            log.dim(f"no picture of the form was kept: {str(exc).splitlines()[0][:120]}")
            return ""
        return str(path)
