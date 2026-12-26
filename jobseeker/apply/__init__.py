"""Applying through a company's own form.

    sites     which forms may be opened, and at what address
    matcher   what goes in each field, or that nobody has answered it yet
    browser   reading, filling and submitting the form in Chrome

The rule all three share: a field is filled from the profile, from an answer the
applicant saved, or not at all. Nothing here guesses.
"""

from .matcher import Field, Plan, plan_form, question_key
from .sites import form_url, is_allowed, provider_for

__all__ = [
    "Field", "Plan", "plan_form", "question_key", "form_url", "is_allowed", "provider_for",
]
