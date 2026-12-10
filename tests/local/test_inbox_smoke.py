"""Runs the parsers over the REAL emails in var/inbox (git-ignored). Skipped when the folder is
absent, so it never runs in a clean checkout. It checks that no real email makes a parser raise
and that every email is either understood or reported."""

from pathlib import Path

import pytest

from jobpilot.emails import EmailKind, parse_email

INBOX = Path(__file__).resolve().parents[2] / "var" / "inbox"
FILES = sorted(INBOX.glob("*.eml")) if INBOX.exists() else []


@pytest.mark.skipif(not FILES, reason="no emails in var/inbox")
@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name[:50])
def test_real_email_is_understood_or_reported(path):
    p = parse_email(path)
    if p.kind == EmailKind.UNKNOWN:
        assert p.incidents, "an unknown email must come with an incident"
    elif p.kind.name.startswith("LINKEDIN") and p.kind != EmailKind.LINKEDIN_OTHER:
        assert p.cards, f"{p.kind}: no cards read and no explanation"
        assert all(c.external_job_id for c in p.cards)
    elif p.kind == EmailKind.EXTERNAL_CONFIRMATION:
        assert p.confirmation and (p.confirmation.company_name or p.confirmation.sender_domain)
