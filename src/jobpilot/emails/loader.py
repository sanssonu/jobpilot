from __future__ import annotations

import email
import email.policy
from datetime import UTC, datetime
from email.message import EmailMessage
from email.utils import parsedate_to_datetime
from pathlib import Path

from jobpilot.emails.text import html_to_text


def load(source: bytes | str | Path | EmailMessage) -> EmailMessage:
    if isinstance(source, EmailMessage):
        return source
    raw = Path(source).read_bytes() if isinstance(source, (str, Path)) else source
    return email.message_from_bytes(raw, policy=email.policy.default)  # type: ignore[return-value]


def plain_text(msg: EmailMessage) -> str:
    part = msg.get_body(preferencelist=("plain",))
    return part.get_content() if part else ""


def body_text(msg: EmailMessage) -> str:
    """Plain text if the email has it, otherwise the HTML turned into text."""
    text = plain_text(msg)
    if text.strip():
        return text
    html = msg.get_body(preferencelist=("html",))
    return html_to_text(html.get_content()) if html else ""


def received_at(msg: EmailMessage) -> datetime | None:
    raw = msg.get("Date")
    if not raw:
        return None
    try:
        dt = parsedate_to_datetime(str(raw))
    except (TypeError, ValueError):
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)
