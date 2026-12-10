"""Sync one ATS board into the database: new jobs, refreshed jobs, closed jobs, source health.

Every run is recorded (``SourceRun``). A failure never raises out of here: it is counted, and
after ``DEGRADE_AFTER`` in a row the source is marked DEGRADED and an incident is opened.
"""

from __future__ import annotations

import time
from datetime import UTC, datetime

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jobpilot.db.models import Job, JobSource, JobSourceObservation, SourceIncident, SourceRun
from jobpilot.ingest.applications import link_pending_applications
from jobpilot.ingest.jobs import normalize_title
from jobpilot.sources.fetch import fetch_board
from jobpilot.sources.models import RawJob, SourceError

DEGRADE_AFTER = 3


async def _incident(session: AsyncSession, source: JobSource, run: SourceRun, code: str, msg: str):
    open_one = await session.scalar(
        select(SourceIncident).where(
            SourceIncident.source_id == source.source_id,
            SourceIncident.incident_type == code,
            SourceIncident.status == "OPEN",
        )
    )
    if open_one is None:
        session.add(
            SourceIncident(
                source_id=source.source_id,
                run_id=run.run_id,
                incident_type=code,
                severity="WARNING",
                original_url=source.base_url,
                observed_provider=source.ats_provider,
                description=msg[:500],
            )
        )


def _apply(job: Job, raw: RawJob) -> None:
    job.original_title, job.canonical_title = raw.title, normalize_title(raw.title)
    job.locations, job.workplace_type = raw.locations, raw.workplace
    job.description_text, job.description_hash = raw.description, raw.description_hash
    job.salary_text, job.application_url = raw.salary_text, raw.url
    if raw.posted_at:
        job.posted_at = raw.posted_at


async def sync_source(
    session: AsyncSession, source: JobSource, client: httpx.AsyncClient
) -> SourceRun:
    started, t0 = datetime.now(UTC), time.monotonic()
    run = SourceRun(source_id=source.source_id, status="RUNNING", started_at=started)
    session.add(run)
    source.last_attempt_at = started
    await session.flush()
    board = (source.connector_config or {}).get("board")
    try:
        if not (source.company_id and source.ats_provider and board):
            raise SourceError("NOT_CONFIGURED", "needs a company, a provider and a board")
        raws, run.http_status = await fetch_board(client, source.ats_provider, board)
        previously = await session.scalar(
            select(JobSourceObservation.observation_id)
            .where(
                JobSourceObservation.source_id == source.source_id,
                JobSourceObservation.source_status == "ACTIVE",
            )
            .limit(1)
        )
        if not raws and previously:  # an empty feed after a full one is far likelier a glitch
            raise SourceError("EMPTY_FEED", "feed returned no jobs; nothing was closed", 200)
    except SourceError as exc:
        run.status, run.error_code, run.error_message = "FAILED", exc.code, str(exc)[:500]
        run.http_status = run.http_status or exc.http_status
        source.consecutive_failures += 1
        if source.consecutive_failures >= DEGRADE_AFTER or exc.code in {
            "BOARD_NOT_FOUND",
            "SCHEMA_CHANGED",
        }:
            source.status = "DEGRADED" if exc.code != "BOARD_NOT_FOUND" else "NEEDS_REVIEW"
            await _incident(session, source, run, exc.code, str(exc))
        return await _finish(session, run, t0)

    seen = set()
    for raw in raws:
        if raw.external_id in seen:
            continue
        seen.add(raw.external_id)
        obs = await session.scalar(
            select(JobSourceObservation).where(
                JobSourceObservation.source_id == source.source_id,
                JobSourceObservation.external_job_id == raw.external_id,
            )
        )
        if obs is None:
            job = Job(company_id=source.company_id, canonical_title="", original_title="")
            _apply(job, raw)
            job.first_seen_at = job.last_seen_at = started
            session.add(job)
            await session.flush()
            session.add(
                JobSourceObservation(
                    job_id=job.job_id,
                    source_id=source.source_id,
                    external_job_id=raw.external_id,
                    source_job_url=raw.url,
                    origin="ats",
                    observed_at=started,
                    last_seen_at=started,
                )
            )
            run.new_jobs += 1
            await link_pending_applications(session, job)
        else:
            job = await session.get(Job, obs.job_id)
            changed = (
                job.description_hash != raw.description_hash or job.original_title != raw.title
            )
            _apply(job, raw)
            job.last_seen_at, job.status = started, "ACTIVE"
            obs.last_seen_at, obs.source_status = started, "ACTIVE"
            run.updated_jobs += int(changed)

    gone = await session.scalars(
        select(JobSourceObservation).where(
            JobSourceObservation.source_id == source.source_id,
            JobSourceObservation.source_status == "ACTIVE",
            JobSourceObservation.external_job_id.not_in(seen),
        )
    )
    for obs in gone:
        obs.source_status = "CLOSED"
        job = await session.get(Job, obs.job_id)
        others = await session.scalar(
            select(JobSourceObservation.observation_id)
            .where(
                JobSourceObservation.job_id == obs.job_id,
                JobSourceObservation.source_status == "ACTIVE",
                JobSourceObservation.observation_id != obs.observation_id,
            )
            .limit(1)
        )
        if others is None:
            job.status = "CLOSED"
        run.closed_jobs += 1

    run.jobs_found, run.status = len(seen), "SUCCESS"
    source.consecutive_failures, source.last_success_at = 0, started
    if source.status in {"PENDING", "DEGRADED", "VALIDATING"}:
        source.status = "ACTIVE"
    return await _finish(session, run, t0)


async def _finish(session: AsyncSession, run: SourceRun, t0: float) -> SourceRun:
    run.completed_at = datetime.now(UTC)
    run.duration_ms = int((time.monotonic() - t0) * 1000)
    await session.flush()
    return run
