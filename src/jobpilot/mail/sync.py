"""Read the labelled mailbox and ingest what is new."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from jobpilot.ingest.pipeline import IngestReport, ingest_messages
from jobpilot.mail.gmail import GmailReader, build_query


async def sync_mailbox(
    session: AsyncSession, reader: GmailReader, *, label: str, days: int, limit: int
) -> IngestReport:
    messages = await reader.fetch(build_query(label, days), limit)
    report = await ingest_messages(session, [(m.gmail_id, m.raw) for m in messages])
    return report
