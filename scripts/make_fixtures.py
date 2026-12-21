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
    "email_hire_inmail_initial_single_01": "linkedin_recruiter_message",
    "Thank You for Your Application": "qure_confirmation",
    "resume was viewed": "instahyre_resume_viewed",
    "Job application successful.": "ust_ripplehire_confirmation",
    "Your application to the D. E. Shaw group": "deshaw_confirmation",
    "Bridgestone": "linkedin_alert_ai_engineer",
    "job at KPMG India": "linkedin_alert_single",
    "KPMG India’s Generative AI": "linkedin_alert_batch",
}
PRIVATE_TERMS = ROOT / "var" / "private_terms.txt"  # git-ignored: YOUR name, address, contacts
TEXT_REPLACEMENTS = [
    (re.compile(r"[\w.+-]+@gmail\.com", re.I), "candidate@example.com"),
    (
        re.compile(r"This email was intended for .*?\)", re.S),
        "This email was intended for Test Candidate (Test Headline)",
    ),
]


def private_replacements() -> list[tuple[re.Pattern, str]]:
    """Lines of ``regex => replacement`` from var/private_terms.txt, so no personal string is
    ever written into the repository. Create the file before running this script."""
    if not PRIVATE_TERMS.exists():
        raise SystemExit(f"Create {PRIVATE_TERMS} first: one 'regex => replacement' per line.")
    out = []
    for line in PRIVATE_TERMS.read_text().splitlines():
        if "=>" in line and not line.lstrip().startswith("#"):
            pattern, repl = (x.strip() for x in line.split("=>", 1))
            out.append((re.compile(pattern, re.I), repl))
    return out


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
    text = re.sub(r"https?://[^\s>\"')\]]+", lambda m: _scrub_url(m.group(0)), text)
    for pattern, repl in [*private_replacements(), *TEXT_REPLACEMENTS]:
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
