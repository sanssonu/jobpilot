"""Instahyre notifications. Only "a recruiter viewed your resume" is understood so far.

This is a signal, not a job: it is kept as a count and the role the recruiter looked at. The
recruiter's name and company are deliberately not stored.
"""

from __future__ import annotations

import re

from jobpilot.emails.text import clean

_COUNT = re.compile(r"(\d{1,3}) recruiters? (?:has|have) recently viewed", re.I)
_ROLE = re.compile(r"Viewed your resume for (.{3,160}?)\s+They will get in touch", re.I)


def read_resume_viewed(text: str) -> dict:
    flat = " ".join(text.split())
    count = _COUNT.search(flat)
    role = _ROLE.search(flat)
    return {
        "portal": "Instahyre",
        "event": "RESUME_VIEWED",
        "count": int(count.group(1)) if count else 1,
        "role": clean(role.group(1))[:160] if role else None,
    }
