from __future__ import annotations

from email.message import EmailMessage
from pathlib import Path

from jobpilot.emails import confirmation, instahyre, linkedin
from jobpilot.emails.classify import classify
from jobpilot.emails.loader import body_text, load, plain_text, received_at
from jobpilot.emails.models import EmailKind, Incident, IncidentCode, ParsedEmail
from jobpilot.emails.text import clean


def parse_email(
    source: bytes | str | Path | EmailMessage, *, include_similar: bool = False
) -> ParsedEmail:
    """Parse one email. Never raises on a malformed layout: problems become incidents.

    ``include_similar`` keeps LinkedIn's "similar jobs" cards in ``cards``; by default they are
    kept apart because they are recommendations, not jobs the user asked about.
    """
    msg = load(source)
    kind, incidents = classify(msg)
    parsed = ParsedEmail(
        kind=kind,
        message_id=clean(str(msg.get("Message-ID", ""))) or None,
        received_at=received_at(msg),
        sender=clean(str(msg.get("From", ""))) or None,
        subject=clean(str(msg.get("Subject", ""))) or None,
        incidents=incidents,
    )
    if kind in (
        EmailKind.LINKEDIN_JOB_ALERT,
        EmailKind.LINKEDIN_SAVED_JOB,
        EmailKind.LINKEDIN_APPLICATION_CONFIRMATION,
    ):
        text = plain_text(msg)
        result = linkedin.read_cards(text)
        parsed.incidents += result.incidents
        parsed.similar_cards = result.similar
        if kind == EmailKind.LINKEDIN_APPLICATION_CONFIRMATION:
            parsed.applied_on = linkedin.applied_date(text)
            parsed.cards = result.cards[:1]  # the first card is the job that was applied to
            parsed.similar_cards = result.cards[1:] + result.similar
        else:
            parsed.cards = result.cards
        if include_similar:
            parsed.cards += parsed.similar_cards
            parsed.similar_cards = []
        if not parsed.cards:
            parsed.incidents.append(
                Incident(code=IncidentCode.SCHEMA_CHANGED, detail="no job cards could be read")
            )
    elif kind == EmailKind.LINKEDIN_RECRUITER_MESSAGE:
        card = linkedin.read_recruiter_message(plain_text(msg))
        if card is None:
            parsed.incidents.append(
                Incident(code=IncidentCode.SCHEMA_CHANGED, detail="no job in the recruiter message")
            )
        else:
            parsed.cards = [card]
    elif kind == EmailKind.INSTAHYRE_RESUME_VIEWED:
        parsed.signal = instahyre.read_resume_viewed(body_text(msg))
    elif kind == EmailKind.EXTERNAL_CONFIRMATION:
        parsed.confirmation = confirmation.extract(msg)
    return parsed
