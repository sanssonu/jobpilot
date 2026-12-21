from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jobpilot.db.models import Job, JobSource, JobSourceObservation
from jobpilot.emails.models import JobCard
from jobpilot.ingest.companies import resolve_company

_ROMAN = {"ii": "2", "iii": "3", "iv": "4"}  # "SDE III" and "SDE-3" are the same level


def normalize_title(title: str) -> str:
    words = re.sub(r"[^a-z0-9+#]+", " ", title.lower()).split()
    return " ".join(_ROMAN.get(w, w) for w in words)


@dataclass
class UpsertResult:
    job: Job
    job_created: bool
    observation_created: bool
    company_created: bool


async def portal_source(session: AsyncSession, portal: str = "LinkedIn") -> JobSource:
    return await session.scalar(
        select(JobSource).where(
            JobSource.source_name == f"{portal} (alert emails)",
            JobSource.source_type == "ALERT_EMAIL",
        )
    ) or _missing(portal)


def _missing(portal: str):
    raise RuntimeError(f"portal source '{portal}' is not seeded: run scripts/import_job_tracker.py")


async def upsert_card(
    session: AsyncSession,
    card: JobCard,
    *,
    source: JobSource,
    origin: str,
    message_id: str | None,
    seen_at: datetime,
) -> UpsertResult | None:
    """Store one job card. Exact match is (source, external job id); no id means skipped."""
    if not card.external_job_id:
        return None
    obs = await session.scalar(
        select(JobSourceObservation).where(
            JobSourceObservation.source_id == source.source_id,
            JobSourceObservation.external_job_id == card.external_job_id,
        )
    )
    if obs is not None:
        obs.last_seen_at = max(obs.last_seen_at, seen_at)
        job = await session.get(Job, obs.job_id)
        job.last_seen_at = max(job.last_seen_at, seen_at)
        return UpsertResult(job, False, False, False)

    company, company_created = await resolve_company(session, card.company, origin="email")
    if company is None:
        return None
    job = Job(
        company_id=company.company_id,
        canonical_title=normalize_title(card.title),
        original_title=card.title,
        locations=[card.location] if card.location else [],
        workplace_type=card.work_mode.value,
        salary_text=card.salary_text,
        application_url=card.job_url,
        first_seen_at=seen_at,
        last_seen_at=seen_at,
    )
    session.add(job)
    await session.flush()
    session.add(
        JobSourceObservation(
            job_id=job.job_id,
            source_id=source.source_id,
            external_job_id=card.external_job_id,
            source_job_url=card.job_url,
            origin=origin,
            search_name=card.search_name,
            saved_search_id=card.saved_search_id,
            message_id=message_id,
            observed_at=seen_at,
            last_seen_at=seen_at,
        )
    )
    await session.flush()
    return UpsertResult(job, True, True, company_created)
