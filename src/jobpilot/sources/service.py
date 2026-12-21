"""Run the ATS side: activate verified boards, put the rest on hold, sync, and report."""

from __future__ import annotations

from dataclasses import dataclass

import httpx
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jobpilot.db.models import Company, JobSource, SourceMapping
from jobpilot.sources.discovery import activate_mapping
from jobpilot.sources.sync import sync_source

ON_HOLD = "ON_HOLD"


async def activate_verified(session: AsyncSession) -> int:
    """Create a source for every VERIFIED mapping that has none yet."""
    rows = await session.scalars(
        select(SourceMapping).where(
            SourceMapping.verification_status == "VERIFIED", SourceMapping.source_id.is_(None)
        )
    )
    n = 0
    for mapping in list(rows):
        await activate_mapping(session, mapping.mapping_id)
        n += 1
    return n


async def hold_pending(session: AsyncSession) -> int:
    """Park every mapping still waiting for the user. Nothing is read from them."""
    result = await session.execute(
        update(SourceMapping)
        .where(SourceMapping.verification_status == "PENDING", SourceMapping.source_id.is_(None))
        .values(verification_status=ON_HOLD)
    )
    return result.rowcount or 0


@dataclass
class SyncLine:
    source: str
    status: str
    jobs_found: int = 0
    new_jobs: int = 0
    updated_jobs: int = 0
    closed_jobs: int = 0
    error: str | None = None


async def sync_all(
    session: AsyncSession, client: httpx.AsyncClient, only: str | None = None
) -> list[SyncLine]:
    """Sync every ATS source that is not disabled. One source failing never stops the others."""
    q = select(JobSource).where(
        JobSource.source_type == "ATS_BOARD", JobSource.status.not_in(["DISABLED", "BLOCKED"])
    )
    out = []
    for src in await session.scalars(q.order_by(JobSource.source_name)):
        if only and only.lower() not in src.source_name.lower():
            continue
        run = await sync_source(session, src, client)
        await session.commit()
        out.append(
            SyncLine(
                src.source_name, run.status, run.jobs_found, run.new_jobs, run.updated_jobs,
                run.closed_jobs, run.error_code,
            )
        )  # fmt: skip
    return out


async def list_sources(session: AsyncSession) -> list[dict]:
    rows = await session.execute(
        select(JobSource, Company.canonical_name)
        .join(Company, Company.company_id == JobSource.company_id, isouter=True)
        .where(JobSource.source_type == "ATS_BOARD")
        .order_by(Company.canonical_name)
    )
    return [
        {
            "company": name,
            "provider": s.ats_provider,
            "board": (s.connector_config or {}).get("board"),
            "status": s.status,
            "last_success_at": s.last_success_at.isoformat() if s.last_success_at else None,
            "consecutive_failures": s.consecutive_failures,
        }
        for s, name in rows.all()
    ]


async def held_mappings(session: AsyncSession) -> list[dict]:
    rows = await session.execute(
        select(SourceMapping, Company.canonical_name)
        .join(Company, Company.company_id == SourceMapping.company_id)
        .where(SourceMapping.verification_status.in_(["PENDING", ON_HOLD]))
        .order_by(Company.canonical_name)
    )
    return [
        {"company": n, "provider": m.ats_provider, "board": m.board_identifier,
         "status": m.verification_status}
        for m, n in rows.all()
    ]  # fmt: skip
