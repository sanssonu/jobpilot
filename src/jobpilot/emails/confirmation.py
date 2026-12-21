"""Detect and read "your application was received" emails from companies and ATS systems.

These have no common format (a short one carries only a company name), so extraction is a set of
independent patterns and every field is optional. Matching to a job happens later, with a
confidence level that depends on which fields were present.
"""

from __future__ import annotations

import re
from email.message import EmailMessage
from email.utils import parseaddr

from jobpilot.emails.loader import body_text
from jobpilot.emails.models import ExternalConfirmation
from jobpilot.emails.text import clean

_CONFIRM = re.compile(
    r"(application (?:has been |was |is |is now )?"
    r"(?:received|confirmed|submitted|successful|complete)"
    r"|(?:we(?:'|’)?ve|we have) received your application"
    r"|thank you for (?:applying|your application|your interest in)"
    r"|(?:job )?application (?:confirmation|successful)"
    r"|you(?:'|’)?ve (?:successfully )?applied"
    r"|your application (?:to|for|with) )",
    re.I,
)
_NEGATIVE = re.compile(
    r"(unfortunately|not (?:be )?moving forward|regret to inform|will not be proceeding"
    r"|decided to (?:move forward|proceed) with (?:other|another)|not selected)",
    re.I,
)
_SENTENCE_START = (
    r"Click|Please|Thank|Thanks|Powered|Regards|Sincerely|Visit|To view|If you|You can|We will"
    r"|Our team|Kind|Best|Dear|Disclaimer"
)
_POSITION = re.compile(
    rf"position of (.{{3,160}}?) at ([^.!\n]{{2,80}}?)(?=\s+(?:{_SENTENCE_START})\b|[.!\n]|$)",
    re.I,
)
_POSITION_AT = re.compile(
    rf"(?:application|applying) for the (.{{3,120}}?) (?:position|role) at "
    rf"((?:[^.!\n]|\.(?=\w)){{2,80}}?)(?=\s+(?:{_SENTENCE_START})\b|\.(?!\w)|[!\n]|$)",
    re.I,
)
_SUBJECT_COMPANY = re.compile(
    r"application (?:to|with|at|for) (?:the )?(.{2,60}?)(?: group| team| careers)?$", re.I
)
_APP_ID = re.compile(
    r"application\s*(?:id|number|no\.?|ref(?:erence)?(?: number)?)\s*[:#]?\s*"
    r"([A-Z0-9][A-Z0-9-]{3,30})",
    re.I,
)
_GENERIC_NAME_WORDS = {
    "talent",
    "acquisition",
    "careers",
    "career",
    "recruiting",
    "recruitment",
    "recruiter",
    "hr",
    "jobs",
    "team",
    "noreply",
    "no-reply",
    "hiring",
    "human",
    "resources",
    "notifications",
    "notification",
    "support",
    "do",
    "not",
    "reply",
    "the",
    "capital",
    "people",
}
_ATS_DOMAINS = {
    "ripplehire.com": "RIPPLEHIRE",
    "greenhouse.io": "GREENHOUSE",
    "greenhouse-mail.io": "GREENHOUSE",
    "lever.co": "LEVER",
    "myworkday.com": "WORKDAY",
    "myworkdayjobs.com": "WORKDAY",
    "smartrecruiters.com": "SMARTRECRUITERS",
    "workable.com": "WORKABLE",
    "ashbyhq.com": "ASHBY",
    "icims.com": "ICIMS",
    "taleo.net": "TALEO",
    "successfactors.com": "SUCCESSFACTORS",
    "jobvite.com": "JOBVITE",
    "recruitee.com": "RECRUITEE",
    "teamtailor.com": "TEAMTAILOR",
}
_SECOND_LEVEL = {"co", "com", "org", "net", "gov", "ac", "edu"}


def registrable_domain(address: str) -> str | None:
    host = address.rsplit("@", 1)[-1].strip().lower().strip(">")
    labels = [p for p in host.split(".") if p]
    if len(labels) < 2:
        return None
    if len(labels) >= 3 and labels[-1].__len__() == 2 and labels[-2] in _SECOND_LEVEL:
        return ".".join(labels[-3:])
    return ".".join(labels[-2:])


def is_confirmation(subject: str, text: str) -> bool:
    haystack = f"{subject}\n{text[:4000]}"
    return bool(_CONFIRM.search(haystack)) and not _NEGATIVE.search(haystack)


def is_rejection(subject: str, text: str) -> bool:
    return bool(_NEGATIVE.search(f"{subject}\n{text[:4000]}"))


def _name_from_sender(display: str) -> str | None:
    words = [w for w in re.split(r"[\s_|,]+", display) if w]
    kept = [w for w in words if w.lower().strip(".") not in _GENERIC_NAME_WORDS]
    name = clean(" ".join(kept))
    return name or None


def extract(msg: EmailMessage) -> ExternalConfirmation:
    subject = clean(str(msg.get("Subject", "")))
    text = re.sub(r"\s+", " ", body_text(msg))
    display, address = parseaddr(str(msg.get("From", "")))
    reply_domain = registrable_domain(parseaddr(str(msg.get("Reply-To", "")))[1] or "")
    sender_domain = registrable_domain(address)
    out = ExternalConfirmation(sender_domain=sender_domain)
    for domain in (reply_domain, sender_domain):
        if domain in _ATS_DOMAINS:
            out.ats_hint = _ATS_DOMAINS[domain]
            break

    if (m := _APP_ID.search(text)) is not None:
        out.application_id = clean(m.group(1))

    company: tuple[str, str] | None = None
    if (m := _POSITION.search(text) or _POSITION_AT.search(text)) is not None:
        out.title = clean(m.group(1))
        company = (clean(m.group(2)), "body")
    elif (m := _SUBJECT_COMPANY.search(subject)) is not None:
        company = (clean(m.group(1)), "subject")
    if company is None and display and (name := _name_from_sender(display)):
        company = (name, "sender_name")
    if company is not None:
        out.company_name, out.company_source = company
    return out
