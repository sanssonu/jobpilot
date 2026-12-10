"""Make scrubbed test fixtures from the real emails in var/inbox (which is git-ignored).

    .venv/bin/python scripts/make_fixtures.py

Removes the owner's name, address and headline, connection names, tracking tokens and
account-specific ids, and drops the HTML part of LinkedIn emails (the parsers read plain text).
Job ids and company/job text are public and kept. ``tests/unit/emails/test_fixtures_clean.py``
fails if any personal string survives, so fixtures cannot be committed dirty.
"""

from __future__ import annotations

import re
import sys
from email.message import EmailMessage
from email.utils import parseaddr
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from jobpilot.emails.loader import load

ROOT = Path(__file__).resolve().parents[1]
INBOX, OUT = ROOT / "var" / "inbox", ROOT / "tests" / "fixtures" / "emails"

NAMES = {  # a stable fixture name per real email, keyed by template / subject
    "email_jobs_saved_job_reminder_01": "linkedin_saved_job",
    "email_application_confirmation_with_nba_01": "linkedin_application_confirmation",
    "Job application successful.": "ust_ripplehire_confirmation",
    "Your application to the D. E. Shaw group": "deshaw_confirmation",
    "Bridgestone": "linkedin_alert_ai_engineer",
    "job at KPMG India": "linkedin_alert_single",
    "KPMG India’s Generative AI": "linkedin_alert_batch",
}
TEXT_REPLACEMENTS = [
    (re.compile(r"Sonakshi Bhardwaj", re.I), "Test Candidate"),
    (re.compile(r"Sonakshi", re.I), "Test"),
    (re.compile(r"[\w.+-]+@gmail\.com", re.I), "candidate@example.com"),
    (re.compile(r"Shubhangi Gupta"), "Connection Name"),
    (re.compile(r"Claude Code Delhi Organiser"), "Connection Headline"),
    (re.compile(r"RH7264815"), "RH1234567"),
    (
        re.compile(r"This email was intended for .*?\)", re.S),
        "This email was intended for Test Candidate (Test Headline)",
    ),
]
_ids: dict[str, str] = {}


def _fake_id(real: str) -> str:
    return _ids.setdefault(real, str(1000000000 + len(_ids)))


def _scrub_url(url: str) -> str:
    u = urlparse(url)
    q = parse_qs(u.query)
    if re.search(r"/jobs/view/\d+", u.path):
        return (
            f"https://www.linkedin.com{re.sub(r'(/comm)?(/jobs/view/\d+/?).*', r'/comm\2', u.path)}"
        )
    if m := re.search(r"/jobs/jam/manage/(\d+)", u.path):
        return f"https://www.linkedin.com/jobs/jam/manage/{_fake_id(m.group(1))}"
    if "keywords" in q:
        geo = f"&geoId={q['geoId'][0]}" if "geoId" in q else ""
        kw = q["keywords"][0].replace(" ", "%20")
        return f"https://www.linkedin.com/jobs/search-results/?keywords={kw}{geo}"
    return "https://example.invalid/x"


def scrub(text: str) -> str:
    text = re.sub(r"https?://[^\s>\"')]+", lambda m: _scrub_url(m.group(0)), text)
    for pattern, repl in TEXT_REPLACEMENTS:
        text = pattern.sub(repl, text)
    return text


def fixture_name(msg, index: dict[str, int]) -> str:
    template = str(msg.get("X-LinkedIn-Template", ""))
    subject = str(msg.get("Subject", ""))
    for key, name in NAMES.items():
        if key == template or key in subject:
            return name
    if template == "email_job_alert_digest_01":
        index["alert"] = index.get("alert", 0) + 1
        return f"linkedin_alert_{index['alert']}"
    return f"other_{index.setdefault('other', 0) + 1}"


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    index: dict[str, int] = {}
    for path in sorted(INBOX.glob("*.eml")):
        msg = load(path)
        name = fixture_name(msg, index)
        out = EmailMessage()
        for header in (
            "From",
            "Subject",
            "Date",
            "Reply-To",
            "X-LinkedIn-Class",
            "X-LinkedIn-Template",
        ):
            if msg.get(header):
                out[header] = scrub(str(msg[header]))
        out["To"] = "candidate@example.com"
        out["Message-ID"] = f"<{name}@fixture.invalid>"
        is_linkedin = parseaddr(str(msg["From"]))[1].endswith("linkedin.com")
        part = msg.get_body(preferencelist=("plain",)) if is_linkedin else None
        if part is not None:
            out.set_content(scrub(part.get_content()))
        else:
            html = msg.get_body(preferencelist=("html", "plain"))
            out.set_content(scrub(html.get_content()), subtype=html.get_content_subtype())
        (OUT / f"{name}.eml").write_bytes(bytes(out))
        print(f"{path.name[:60]:62} -> {name}.eml")
    return 0


if __name__ == "__main__":
    sys.exit(main())
