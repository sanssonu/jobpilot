"""Ingest emails: parse, store, match. Each email is its own transaction and is ingested once."""

from __future__ import annotations

import hashlib
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from jobpilot.db.models import ProcessedEmail
from jobpilot.emails import EmailKind, ParsedEmail, parse_email
from jobpilot.ingest import applications, jobs

HANDLED = {
    EmailKind.LINKEDIN_JOB_ALERT,
    EmailKind.LINKEDIN_SAVED_JOB,
    EmailKind.LINKEDIN_APPLICATION_CONFIRMATION,
    EmailKind.LINKEDIN_RECRUITER_MESSAGE,
    EmailKind.INSTAHYRE_RESUME_VIEWED,
    EmailKind.EXTERNAL_CONFIRMATION,
}


@dataclass
class IngestReport:
    files: int = 0
    ingested: int = 0
    already_done: int = 0
    not_ingested: list[str] = field(default_factory=list)  # unknown / unhandled emails, with why
    failed: list[str] = field(default_factory=list)
    by_kind: Counter = field(default_factory=Counter)
    jobs_created: int = 0
    jobs_seen_again: int = 0
    wishlist_added: int = 0
    applications_created: int = 0
    applications_updated: int = 0
    linked_on_arrival: int = 0
    companies_created: int = 0
    review_items: int = 0
    duplicates: int = 0
    signals: int = 0


def _message_id(parsed: ParsedEmail, raw: bytes) -> str:
    return parsed.message_id or "sha256:" + hashlib.sha256(raw).hexdigest()


async def ingest_email(
    session: AsyncSession, raw: bytes, report: IngestReport, name: str = ""
) -> None:
    parsed = parse_email(raw)
    report.files += 1
    if parsed.kind not in HANDLED:
        why = ", ".join(i.code.value for i in parsed.incidents) or parsed.kind.value
        report.not_ingested.append(f"{name or parsed.subject}: {why}")
        return
    mid = _message_id(parsed, raw)
    if await session.get(ProcessedEmail, mid) is not None:
        report.already_done += 1
        return
    seen_at = parsed.received_at or datetime.now(UTC)

    if parsed.kind == EmailKind.INSTAHYRE_RESUME_VIEWED:
        report.signals += 1

    elif parsed.kind in (
        EmailKind.LINKEDIN_JOB_ALERT,
        EmailKind.LINKEDIN_SAVED_JOB,
        EmailKind.LINKEDIN_RECRUITER_MESSAGE,
    ):
        source = await jobs.portal_source(session, "LinkedIn")
        origin = {
            EmailKind.LINKEDIN_SAVED_JOB: "saved",
            EmailKind.LINKEDIN_RECRUITER_MESSAGE: "recruiter",
        }.get(parsed.kind, "alert")
        for card in parsed.cards:
            res = await jobs.upsert_card(
                session, card, source=source, origin=origin, message_id=mid, seen_at=seen_at
            )
            if res is None:
                continue
            report.companies_created += res.company_created
            if res.job_created:
                report.jobs_created += 1
                if await applications.link_pending_applications(session, res.job):
                    report.linked_on_arrival += 1
            else:
                report.jobs_seen_again += 1
            if origin == "saved" and await applications.ensure_wishlist(
                session, res.job, card, mid
            ):
                report.wishlist_added += 1

    elif parsed.kind == EmailKind.LINKEDIN_APPLICATION_CONFIRMATION:
        source = await jobs.portal_source(session, "LinkedIn")
        card = parsed.cards[0]
        res = await jobs.upsert_card(
            session, card, source=source, origin="applied", message_id=mid, seen_at=seen_at
        )
        if res is not None:
            report.companies_created += res.company_created
            report.jobs_created += res.job_created
            out = await applications.record_linkedin_application(
                session, res.job, card, parsed, mid
            )
            _count(report, out)

    else:  # EXTERNAL_CONFIRMATION
        out = await applications.record_external_confirmation(session, parsed, mid)
        report.companies_created += out.company_created
        _count(report, out)

    session.add(
        ProcessedEmail(
            message_id=mid,
            kind=parsed.kind.value,
            received_at=parsed.received_at,
            summary={
                "subject": parsed.subject,
                "cards": len(parsed.cards),
                **({"signal": parsed.signal} if parsed.signal else {}),
            },
        )
    )
    report.ingested += 1
    report.by_kind[parsed.kind.value] += 1


def _count(report: IngestReport, out: applications.Outcome) -> None:
    report.applications_created += out.created
    report.applications_updated += out.updated
    report.duplicates += out.duplicate
    report.review_items += out.review_items


async def ingest_messages(session: AsyncSession, items: list[tuple[str, bytes]]) -> IngestReport:
    """Ingest (name, raw message) pairs, oldest first. One bad email never stops the rest."""
    report = IngestReport()
    stamped = [
        (parse_email(raw).received_at or datetime.min.replace(tzinfo=UTC), name, raw)
        for name, raw in items
    ]
    for _, name, raw in sorted(stamped, key=lambda x: x[0]):
        try:
            async with session.begin_nested():
                await ingest_email(session, raw, report, name)
            await session.commit()
        except Exception as exc:  # recorded, never raised: the whole batch must finish
            report.failed.append(f"{name}: {type(exc).__name__}: {exc}"[:200])
    return report


async def ingest_folder(session: AsyncSession, folder: Path) -> IngestReport:
    """Ingest every .eml in a folder."""
    return await ingest_messages(
        session, [(p.name, p.read_bytes()) for p in sorted(folder.glob("*.eml"))]
    )
