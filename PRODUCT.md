# PRODUCT.md

Durable product context for JobSeeker. Design decisions live in `DESIGN.md`;
this file is what the product *is*, and it should outlast any visual system.

> **Provenance.** Written on 2026-09-03 from the repository itself — README,
> `jobseeker/` source, the pipeline stages, the guardrails in `.env`, and the
> shipped dashboard — rather than from an interview. Lines marked **[assumed]**
> are inference and should be corrected by the owner. Everything else is
> verifiable in the code.

## What it is

An autonomous job application engine. It reads real job descriptions from ATS
boards, scores them against who the owner actually is, writes something specific
to each one, and applies by the rules the owner has set: by email, or by filling
in the company's own form.

It is a **personal tool for one person today**. The owner wants it to be good
enough to open to other people one day, so the screens explain themselves and
assume nothing about how the engine works. There are no accounts, no onboarding
and no billing yet.

## The unique mechanism

Explainable scoring, plus limits the owner sets.

Every role gets 0–100 assembled from six **named** signals — title fit, skill
overlap, seniority, location, freshness, and how much description there is to
work with. The breakdown is stored with the job, so the product can always say
*why* something was skipped instead of showing a mysterious number. Roles can
also be blocked outright by senior titles, wrong stacks, or excluded keywords.

Every application needs a yes. By default the owner gives it. On the Autopilot
page they can let anything above a chosen score go out alone. The master switch,
`SEND_ENABLED`, lives in `.env` and no screen can turn it on.

## Who uses it, and the real scene

One person — the repo owner — several times a day, mostly on a laptop, often in
the evening. **[assumed: the evening/laptop bias, from the dark-first theme
preference and the 06:00 Accra automation window.]**

They arrive with one of three questions, in this order:

1. What is waiting for me right now?
2. Which of these roles is worth my afternoon?
3. Is this letter good enough to send in my name?

The dashboard exists to answer those three and little else. Anything that does
not serve one of them is decoration.

## The pipeline

```
discover → score → draft → approve → apply or send → follow up → read replies
```

- **discover** — pulls open roles from Greenhouse, Lever, Ashby, Workable,
  RemoteOK and Arbeitnow. Needs no API key.
- **score** — ranks every role against the profile, with stored reasons.
- **draft** — writes the letter, a CV reordered for the posting, and the email
  that carries them.
- **approve** — the owner, or the owner's score rule.
- **apply** — fills in and submits Greenhouse, Lever and Ashby forms in the
  owner's own Chrome. Stops to ask when it has no answer.
- **send** — email. Capped and paced, suppressed per company by a cooldown. Both
  ways of applying share one daily limit.
- **follow up** — twice, in the original thread, then it stops.
- **read replies** — IMAP sync, matched back to the causing application by
  threading headers, classified, and used to update the funnel. A reply cancels
  every scheduled follow-up for that thread.

## Non-negotiable constraints

These are commitments, not preferences. Breaking one is a bug.

- **The master switch is not on any screen.** The API refuses a live send when the master
  switch is off, whatever the dashboard asks for.
- **No em dashes or en dashes in generated copy.** Anywhere. They are the
  clearest tell of machine-written text, and the style guard enforces it
  absolutely.
- **Nothing generic ships.** A draft is audited for filler, and for whether it
  names the company, names the role, and cites something concrete. A sentence
  that would survive a find-and-replace of the company name is not worth
  sending.
- **No runtime dependencies for the engine.** Playwright is an optional add-on for
  company forms. Everything else runs on the Python standard library
  alone: its own PDF writer, its own HTTP client, SQLite for state,
  `http.server` for the API. Python 3.11+.
- **A form is never guessed at.** Unknown required questions go to the owner.
- **Submit is never pressed twice** for one application, even after a crash.
- **Robot checks are never bypassed**, and automation is never disguised.
- **A company that asks for no AI or automation is skipped.**
- **AI never spends without permission.** It starts off, stays inside the credit the
  owner entered, and stops while some is left. There is also a daily call limit.
- **Secrets stay in `.env` and the database.** Only a scrypt hash of the
  dashboard password is stored, never the password.

## Guardrails (current values)

Live sending is **off**; every send is a dry run until the master switch is
flipped and a confirmation is typed.

| Guardrail | Value |
|---|---|
| Live sending | disabled (`SEND_ENABLED=false`) |
| Daily limit | 12 applications, changed on the Autopilot page (25 at most) |
| Approve alone | off |
| Company forms | off |
| AI calls | 120 a day |
| Per-company cooldown | 45 days |
| Draft threshold | score 55 |
| Send threshold | score 62 |
| Follow-up schedule | day 6, then day 14 |
| Writer | `auto` → OpenAI, then Anthropic, then the template writer |

## What success looks like

The owner opens the dashboard, sees what needs them, decides on a handful of
applications, and closes it. Time-to-decision is the metric that matters, not
volume. A morning where the engine found 300 roles and the owner approved three
good letters is a success; one where they scrolled a lot is not.

## What would make a polished result feel wrong

- Anything that hides or softens the send state. Dry-run versus live must never
  be ambiguous.
- A dashboard that looks like a SaaS analytics product. This is a workshop tool
  for one person, and vanity metrics are noise.
- Automation that quietly does half its job. When a capability is missing, the
  product says which piece and what it would unlock.
- Cheerful copy. The product's voice is plain and specific. **[assumed: from the
  existing copy, which consistently states mechanism over benefit.]**

## Where it runs

On the owner's computer with `./run serve`, which serves the API and the built
dashboard on one port. `./run schedule install` adds a weekday run on a Mac.
Company forms only work there, because they use the owner's Chrome.

Scripts for Azure remain in `deploy/`. The owner has said it does not need to be
on Azure.
