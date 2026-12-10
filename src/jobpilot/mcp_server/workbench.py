"""What the MCP tools do: read the tracker and settle review items.

Every function takes a session and returns plain data. Tools never touch the network and never
submit anything: the only writes are the user's own decisions on review items.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from jobpilot.db.models import Application, Company, Job, ReviewItem
from jobpilot.ingest import review


def _id(value: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except ValueError:
        raise ValueError(f"not a valid id: {value!r}") from None


def _application(a: Application, company: str) -> dict[str, Any]:
    return {
        "application_id": str(a.application_id),
        "legacy_id": a.legacy_tracker_id,
        "company": company,
        "role": a.role,
        "stage": a.stage,
        "source": a.source,
        "applied_at": a.applied_at.isoformat() if a.applied_at else None,
        "job_link": a.job_link,
        "verification": a.verification_level,
        "linked_to_job": a.job_id is not None,
    }


async def _item(session: AsyncSession, item: ReviewItem) -> dict[str, Any]:
    company = await session.get(Company, item.company_id) if item.company_id else None
    app = await session.get(Application, item.application_id) if item.application_id else None
    return {
        "item_id": str(item.item_id),
        "kind": item.kind,
        "company": company.canonical_name if company else None,
        "application": _application(app, company.canonical_name if company else "")
        if app
        else None,
        "details": item.payload,
        "created_at": item.created_at.isoformat(),
    }


async def list_review_items(session: AsyncSession, kind: str | None = None) -> list[dict]:
    return [await _item(session, i) for i in await review.open_items(session, kind)]


async def list_applications(
    session: AsyncSession, stage: str | None = None, limit: int = 50
) -> list[dict]:
    """Real applications, newest first. Wishlist targets are excluded unless asked for."""
    q = (
        select(Application, Company.canonical_name)
        .join(Company, Company.company_id == Application.company_id)
        .order_by(Application.applied_at.desc().nulls_last(), Application.legacy_tracker_id)
        .limit(max(1, min(limit, 200)))
    )
    q = q.where(Application.stage == stage) if stage else q.where(Application.stage != "Wishlist")
    return [_application(a, name) for a, name in (await session.execute(q)).all()]


async def get_status(session: AsyncSession) -> dict[str, Any]:
    by_stage = (
        await session.execute(select(Application.stage, func.count()).group_by(Application.stage))
    ).all()
    open_items = (
        await session.execute(
            select(ReviewItem.kind, func.count())
            .where(ReviewItem.status == "OPEN")
            .group_by(ReviewItem.kind)
        )
    ).all()
    return {
        "applications_by_stage": {stage: n for stage, n in by_stage},
        "jobs_seen": await session.scalar(select(func.count()).select_from(Job)),
        "companies": await session.scalar(select(func.count()).select_from(Company)),
        "open_review_items": {kind: n for kind, n in open_items},
    }


async def confirm_match(session: AsyncSession, item_id: str, job_id: str) -> dict:
    app = await review.confirm_match(session, _id(item_id), _id(job_id))
    return _application(app, (await session.get(Company, app.company_id)).canonical_name)


async def set_role(session: AsyncSession, item_id: str, role: str) -> dict:
    if not role.strip():
        raise ValueError("role must not be empty")
    app = await review.set_role(session, _id(item_id), role)
    return _application(app, (await session.get(Company, app.company_id)).canonical_name)


async def attach_job_link(session: AsyncSession, item_id: str, url: str) -> dict:
    app = await review.attach_job_link(session, _id(item_id), url)
    return _application(app, (await session.get(Company, app.company_id)).canonical_name)


async def dismiss_review_item(session: AsyncSession, item_id: str, reason: str = "") -> dict:
    await review.dismiss(session, _id(item_id), reason)
    return {"item_id": item_id, "status": "DISMISSED"}
