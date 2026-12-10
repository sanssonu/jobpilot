"""Settling review items. Only the user (or a tool acting for them) calls these."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jobpilot.db.models import Application, Job, JobSourceObservation, ReviewItem
from jobpilot.emails.linkedin import canonical_job_url
from jobpilot.ingest.applications import add_event


async def open_items(session: AsyncSession, kind: str | None = None) -> list[ReviewItem]:
    q = select(ReviewItem).where(ReviewItem.status == "OPEN").order_by(ReviewItem.created_at)
    if kind:
        q = q.where(ReviewItem.kind == kind)
    return list(await session.scalars(q))


async def confirm_match(
    session: AsyncSession, item_id: uuid.UUID, job_id: uuid.UUID
) -> Application:
    """The user says: this confirmation is for that job."""
    item = await session.get(ReviewItem, item_id)
    if item is None or item.kind != "CONFIRM_MATCH" or item.application_id is None:
        raise ValueError("not an open confirmation-match item")
    if item.status != "OPEN":
        raise ValueError(f"item already {item.status}")
    job, app = await session.get(Job, job_id), await session.get(Application, item.application_id)
    if job is None or job.company_id != app.company_id:
        raise ValueError("that job belongs to a different company")
    app.job_id, app.job_link = job.job_id, job.application_url
    app.role = app.role or job.original_title
    app.verification_level = "MANUAL"
    app.last_updated = datetime.now(UTC)
    item.status, item.resolved_at = "RESOLVED", datetime.now(UTC)
    item.resolution = {"job_id": str(job_id), "by": "user"}
    add_event(
        session,
        app,
        "LINKED_TO_JOB",
        {"job_id": str(job_id), "how": "user confirmed"},
        item.message_id,
    )
    await session.flush()
    return app


async def set_role(session: AsyncSession, item_id: uuid.UUID, role: str) -> Application:
    """The user names the role for a confirmation that did not say (e.g. a company-only email)."""
    item = await session.get(ReviewItem, item_id)
    if item is None or item.status != "OPEN" or item.application_id is None:
        raise ValueError("not an open item with an application")
    app = await session.get(Application, item.application_id)
    app.role, app.verification_level = role.strip()[:200], "MANUAL"
    item.status, item.resolved_at = "RESOLVED", datetime.now(UTC)
    item.resolution = {"role": app.role, "by": "user"}
    add_event(session, app, "ROLE_SET", {"role": app.role}, item.message_id)
    await session.flush()
    return app


async def dismiss(session: AsyncSession, item_id: uuid.UUID, reason: str = "") -> None:
    item = await session.get(ReviewItem, item_id)
    if item is None or item.status != "OPEN":
        raise ValueError("not an open item")
    item.status, item.resolved_at = "DISMISSED", datetime.now(UTC)
    item.resolution = {"reason": reason, "by": "user"}
    await session.flush()


async def attach_job_link(session: AsyncSession, item_id: uuid.UUID, url: str) -> Application:
    """The user gives the LinkedIn link of the job they applied to.

    If we already know that job (it came through an alert), the confirmation is linked to it. If
    not, only the link is stored: the title cannot be read from LinkedIn without scraping, so the
    item stays open until the user names the role (``set_role``).
    """
    item = await session.get(ReviewItem, item_id)
    if item is None or item.status != "OPEN" or item.application_id is None:
        raise ValueError("not an open item with an application")
    host = (urlparse(url).hostname or "").lower()
    job_id, canonical = canonical_job_url(url)
    if job_id is None or not (host == "linkedin.com" or host.endswith(".linkedin.com")):
        raise ValueError("not a LinkedIn job link (expected .../jobs/view/<number>/)")
    app = await session.get(Application, item.application_id)
    known = await session.scalar(
        select(JobSourceObservation).where(JobSourceObservation.external_job_id == job_id)
    )
    if known is not None:
        return await confirm_match(session, item_id, known.job_id)
    app.job_link = canonical
    app.last_updated = datetime.now(UTC)
    add_event(session, app, "JOB_LINK_ADDED", {"linkedin_job_id": job_id}, item.message_id)
    await session.flush()
    return app
