"""What goes in each field of an application form.

Every field ends in one of three places:

* filled, from the profile or from an answer the applicant saved;
* left blank, when it is optional and nothing is known;
* asked, when it is required and nothing is known. The application then waits.

There is no fourth, "best guess", case. A form asks about visas, criminal
records and past employers next to asking for a phone number, and a wrong answer
there is a false statement signed with someone's name.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable

from ..models import Application, Job
from ..persona import Persona
from .sites import HOSTS

TEXT_KINDS = {"text", "textarea", "email", "tel", "url", "number", "date"}
CHOICE_KINDS = {"select", "radio", "buttons", "combobox"}


@dataclass(slots=True)
class Field:
    """One question as the page shows it."""

    ref: str
    label: str
    kind: str                       # one of the kinds above, checkbox(es) or file
    required: bool = False
    options: list[str] = field(default_factory=list)
    name: str = ""
    accept: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class Fill:
    field: Field
    value: str
    source: str                     # profile | saved | bank:<key> | document | letter | rule


@dataclass(slots=True)
class Plan:
    fills: list[Fill] = field(default_factory=list)
    questions: list[Field] = field(default_factory=list)
    skipped: list[Field] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)

    @property
    def ready(self) -> bool:
        return not self.questions and not self.problems


# ------------------------------------------------------------------- wording


def tidy(label: str) -> str:
    """The question without required marks, runs of spaces or trailing colons."""
    text = re.sub(r"[*✱＊]|\((?:required|optional)\)", " ", label or "", flags=re.I)
    return re.sub(r"\s+", " ", text).strip(" :\n\t")


def _norm(text: str) -> str:
    return re.sub(r"[^\w+#%$€£{}]+", " ", tidy(text).casefold()).strip()


def question_key(label: str, company: str = "") -> str:
    """The identity of a question, the same on every form that words it alike.

    The company's name becomes a placeholder, so "Have you worked at Acme?" and
    "Have you worked at Globex?" are recognised as one question. Nothing fuzzier
    than that is attempted: "do you need a visa" and "can you work without a
    visa" are close in words and opposite in meaning.
    """
    text = _norm(label)
    name = _norm(company)
    if len(name) > 2:
        text = re.sub(rf"(?<!\w){re.escape(name)}(?!\w)", "{company}", text)
    return text[:400]


# Wording that ties a question to one posting, so its answer is not kept.
_ONE_OFF = re.compile(
    r"\b(this|our|the) (role|position|job|office|team|company|location|country|city|opportunity)\b"
    r"|\b(here|us)\b|\{company\}"
)
_PAST_EMPLOYER = re.compile(r"\b(worked|employed|employee|consulted|contractor)\b.*\{company\}")


# "If yes, please explain" means something different under every question.
_FOLLOW_UP = re.compile(
    r"^if\b|\bif (so|yes|no|not|other|applicable)\b|^(other|additional|further|more|details)\b"
    r"|^(please )?(briefly )?(explain|elaborate|specify|describe|share|provide|give|add|tell us)"
    r"( (briefly|more|any|your|the|some|further|additional|relevant|on|this|that|it|here|below|above|why|"
    r"answers?|responses?|reasons?|reasoning|details?|information|context|explanation|comments?))*$"
)


def depends_on_another(label: str) -> bool:
    """Whether a question only makes sense next to the one above it."""
    return bool(_FOLLOW_UP.search(_norm(label)))


# A question made only of these could be about anything. Same list as in form.js.
_VAGUE_WORDS = frozenset(
    "please i we you yes no ok okay do have has am and or the to a an of all it this that these those above below "
    "following read understood understand agree agreed accept accepted confirm confirmed certify consent acknowledge acknowledged "
    "declare statement statements terms true checked on".split()
)


def is_vague(text: str) -> bool:
    return set(_norm(text).split()) <= _VAGUE_WORDS


def belongs_here(label: str, kind: str, options: list[str]) -> bool:
    """Whether an answer means nothing outside the form it was given for."""
    # Ticking a box agrees to something. "I confirm the above is correct" reads the
    # same everywhere and covers something else each time, so it is always asked.
    if kind in {"checkbox", "checkboxes"} and len(options) <= 1:
        return True
    return depends_on_another(label) or is_vague(label)


def reusable(label: str, kind: str, company: str = "", options: list[str] | None = None) -> bool:
    """Whether an answer would normally hold for other companies too."""
    key = question_key(label, company)
    if kind == "textarea" or belongs_here(label, kind, options or []):
        return False
    return not _ONE_OFF.search(key) or bool(_PAST_EMPLOYER.search(key))


# ------------------------------------------------------------------- choices

# "No, I don't identify as a veteran" is an answer, not a refusal to give one.
_DECLINE = re.compile(
    r"\b(don t|do not) (wish|want|care) to\b|\b(prefer|choose|rather|wish|like)( to)? not\b"
    r"|\bnot to (say|answer|disclose|specify|identify|share)\b|\bdecline\b"
)
_DEMOGRAPHIC = re.compile(
    r"\b(gender|sex|sexual|ethnic\w*|race|racial|hispanic|latin[oxa]|veteran|disabilit\w+|disabled|"
    r"lgbt\w*|transgender|religio\w+|marital|pregnan\w+|age range|age group|first generation|"
    r"caste|neurodiver\w+|socio\w*)\b"
)
_PRIVACY = re.compile(r"\b(privacy|personal (data|information)|data (protection|processing)|gdpr)\b")
# The only words a plain "I have read how you use my data" box is made of. One
# word from outside this list and it may be promising something else as well,
# such as a visa status or an age, so the applicant is asked. A list of phrases
# to look out for would always be one phrase short.
_NOTICE_WORDS = frozenset(
    "i ve have has read reviewed received understand understood agree accept acknowledge consent confirm "
    "to the a an and or that this of my your our its their in on by for with as is are be will how s "
    "privacy policy policies notice statement data protection personal information processing process "
    "processed processes collection collected collect use used uses using storage stored store gdpr "
    "candidate candidates applicant applicants recruitment recruiting hiring job application applications "
    "purpose purposes accordance described outlined set out company {company}".split()
)


def pick_option(value: str, options: list[str]) -> str:
    """The option that says exactly this, or an empty string."""
    wanted = _norm(value)
    return next((o for o in options if _norm(o) == wanted), "") if wanted else ""


def is_demographic(label: str) -> bool:
    return bool(_DEMOGRAPHIC.search(_norm(label)))


def is_privacy_notice(item: Field, company: str = "") -> bool:
    text = question_key(" ".join([item.label, *item.options]), company)
    return bool(
        item.kind in {"checkbox", "checkboxes"} and len(item.options) <= 1
        and _PRIVACY.search(text) and set(text.split()) <= _NOTICE_WORDS
    )


# -------------------------------------------------------------- profile facts


def _place(persona: Persona) -> tuple[str, str]:
    """(city, country), read from "City, Country". Blank when not in that form."""
    parts = [p.strip() for p in persona.identity.get("location", "").split(",") if p.strip()]
    return (parts[0], parts[-1]) if len(parts) >= 2 else ("", "")


def _current_job(persona: Persona) -> dict[str, Any]:
    for entry in persona.experience:
        if "present" in str(entry.get("period", "")).casefold():
            return entry
    return {}


def _facts() -> list[tuple[re.Pattern[str], Callable[[Persona], str]]]:
    """Label patterns, matched whole, and the profile fact each one asks for.

    They are anchored at both ends on purpose. "Name" is the applicant, "Name of
    your current manager" is not, and an open ended pattern cannot tell.
    """

    def fact(key: str) -> Callable[[Persona], str]:
        return lambda p: str(p.identity.get(key) or "")

    your = r"(?:(?:please )?(?:enter |provide |share |add )?(?:your |a link to your )?)"
    link = r"(?: (?:url|link|profile|profile url|profile link|page|account))?"
    table = [
        (r"(?:legal )?first name|given name", lambda p: p.first_name),
        (r"(?:legal )?(?:last name|surname)|family name", lambda p: " ".join(p.name.split()[1:])),
        (r"(?:full |legal |full legal )?name|first and last name", lambda p: p.name),
        (r"preferred (?:first )?name", lambda p: p.first_name),
        (r"e ?mail(?: address)?", fact("email")),
        (r"(?:mobile |cell )?(?:tele)?phone(?: number)?|mobile(?: number)?|contact number", fact("phone")),
        (rf"linked ?in{link}", fact("linkedin")),
        (rf"git ?hub{link}", fact("github")),
        (rf"(?:personal )?(?:website|portfolio|site)(?: (?:or|and) (?:website|portfolio))?{link}"
         r"|portfolio website", fact("website")),
        (r"(?:current )?location|where are you (?:currently )?(?:based|located)"
         r"|(?:current )?location city|city and country", fact("location")),
        (r"(?:current )?city(?: of residence)?", lambda p: _place(p)[0]),
        (r"(?:current )?country(?: of residence)?|what is your (?:current )?country of residence"
         r"|(?:which|what) country (?:are you (?:currently )?(?:based|located)|do you (?:currently )?"
         r"(?:live|reside)) in", lambda p: _place(p)[1]),
        (r"pronouns|what are your pronouns", fact("pronouns")),
        (r"current (?:company|employer|organi[sz]ation)", lambda p: _current_job(p).get("company", "")),
        (r"current (?:job )?(?:title|role|position)",
         lambda p: str(_current_job(p).get("role", "")).split(",")[0]),
        (r"when (?:can|could) you start|(?:earliest |desired |available )?start date"
         r"|availability(?: to start)?|when are you available to start", fact("availability")),
    ]
    return [(re.compile(rf"^{your}(?:{pattern})$"), getter) for pattern, getter in table]


_FACTS = _facts()
_HEARD = re.compile(r"\b(how|where) did you (first )?(hear|find out|learn|come across)\b")
_CAREERS_PAGE = re.compile(r"\b(career|careers|jobs?) (page|site|website)\b|^company (web)?site$")
_COVER = re.compile(r"\b(cover|motivation) letter\b")
_CV = re.compile(r"\b(cv|resume|résumé|curriculum vitae)\b")


def _from_profile(item: Field, persona: Persona) -> str:
    label = _norm(item.label)
    for pattern, getter in _FACTS:
        if pattern.match(label):
            return getter(persona).strip()
    return ""


def _from_bank(item: Field, bank: list[dict[str, Any]]) -> tuple[str, str]:
    """A saved long answer and its source, when this question clearly asks for exactly one.

    Phrases of two words or more may appear anywhere in the question. A single
    word ("improve", "strength") only counts when it is nearly the whole
    question, or "What would you improve about our product?" would be answered
    with a paragraph about personal weaknesses.
    """
    label = _norm(item.label)
    found: dict[str, str] = {}
    for entry in bank:
        phrases = [_norm(p) for p in [entry.get("question", ""), *entry.get("asked_as", [])]]
        for phrase in filter(None, phrases):
            if " " not in phrase and len(label.split()) > 3:
                continue
            if re.search(rf"(?<!\w){re.escape(phrase)}s?(?!\w)", label):
                found[entry["key"]] = entry.get("answer", "")
    # Two matches means the question asks two things, and half an answer is a
    # poor answer.
    if len(found) != 1:
        return "", ""
    key, answer = next(iter(found.items()))
    return answer.strip(), f"bank:{key}"


# ---------------------------------------------------------------------- plan


def _usable(item: Field, value: str) -> str:
    """The value in the form this field takes, or empty when it cannot take it."""
    if not value:
        return ""
    if item.kind in {"checkbox", "checkboxes"} or (item.kind in CHOICE_KINDS and item.options):
        if item.kind == "checkboxes":
            chosen = [pick_option(v, item.options) for v in value.split("\n") if v.strip()]
            return "\n".join(chosen) if chosen and all(chosen) else ""
        return pick_option(value, item.options)
    if item.kind == "number":
        return value if re.fullmatch(r"-?\d+(\.\d+)?", value) else ""
    if item.kind == "date":
        return value if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value) else ""
    if item.kind == "url":
        return value if value.startswith(("http://", "https://")) else ""
    return value


def plan_form(
    fields: list[Field],
    persona: Persona,
    job: Job,
    application: Application,
    *,
    saved: Callable[[str], str] = lambda key: "",
    bank: list[dict[str, Any]] | None = None,
    accept_privacy: bool = False,
) -> Plan:
    """Decide every field. `saved` looks an answer up by its question key."""
    plan = Plan()
    keys = [question_key(f.label) for f in fields if belongs_here(f.label, f.kind, f.options)]
    for item in fields:
        if item.kind == "file":
            _plan_file(item, application, plan)
            continue

        if keys.count(question_key(item.label)) > 1:
            # Several "If yes, please explain" boxes on one form cannot be told
            # apart by their words, so one answer must not land in all of them.
            if item.required:
                plan.problems.append(f"the form asks \"{tidy(item.label)[:80]}\" more than once")
            else:
                plan.skipped.append(item)
            continue

        value, source = _decide(item, persona, job, application, saved, bank or [], accept_privacy)
        if value:
            plan.fills.append(Fill(item, value, source))
        elif item.required:
            plan.questions.append(item)
        else:
            plan.skipped.append(item)
    return plan


def _plan_file(item: Field, application: Application, plan: Plan) -> None:
    label = _norm(f"{item.label} {item.name}")
    if _COVER.search(label) or "cover" in item.name.casefold():
        path, what = application.cover_letter_path, "cover letter"
    elif _CV.search(label) or "resume" in item.name.casefold():
        path, what = application.cv_path, "CV"
    elif item.required:
        plan.questions.append(item)
        return
    else:
        plan.skipped.append(item)
        return
    if path and Path(path).is_file():
        plan.fills.append(Fill(item, str(Path(path).resolve()), "document"))
    elif item.required or what == "CV":
        plan.problems.append(f"your {what} is missing from this computer")
    else:
        plan.skipped.append(item)


def _decide(
    item: Field,
    persona: Persona,
    job: Job,
    application: Application,
    saved: Callable[[str], str],
    bank: list[dict[str, Any]],
    accept_privacy: bool,
) -> tuple[str, str]:
    label = _norm(item.label)

    # The applicant's own answer to this exact question beats everything else.
    key = question_key(item.label, job.company_name)
    known_employer = _PAST_EMPLOYER.search(key) and any(
        _norm(str(e.get("company", ""))) == _norm(job.company_name) for e in persona.experience
    )
    if not known_employer:
        answer = _usable(item, saved(key))
        if answer:
            return answer, "saved"

    if is_demographic(item.label):
        # Voluntary by law and nobody's business here. Left blank, or declined
        # when the form insists on something.
        if item.required:
            declined = next((o for o in item.options if _DECLINE.search(_norm(o))), "")
            return declined, "rule"
        return "", ""

    if item.kind in {"checkbox", "checkboxes"}:
        if item.required and accept_privacy and is_privacy_notice(item, job.company_name):
            return (item.options[0] if item.options else item.label), "rule"
        return "", ""

    if _HEARD.search(label) and job.source in HOSTS:
        # Known, not guessed: these jobs are read from the company's own public
        # job board. One pasted in by hand could have come from anywhere.
        if item.kind in CHOICE_KINDS:
            return next((o for o in item.options if _CAREERS_PAGE.search(_norm(o))), ""), "rule"
        return ("Your careers page" if item.required else ""), "rule"

    fact = _usable(item, _from_profile(item, persona))
    if fact:
        return fact, "profile"

    if item.kind == "textarea" and _COVER.search(label):
        return application.body, "letter"
    if item.kind in {"textarea", "text"}:
        return _from_bank(item, bank)
    return "", ""
