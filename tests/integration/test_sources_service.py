import httpx
from sqlalchemy import select

from jobpilot.db.models import Company, Job, JobSource, SourceMapping
from jobpilot.sources.service import (
    activate_verified,
    held_mappings,
    hold_pending,
    list_sources,
    sync_all,
)

JOB = {"id": 1, "title": "AI Engineer", "absolute_url": "https://x.example/1", "content": "x"}


async def mapping(session, name, board, status):
    co = Company(canonical_name=name, normalized_name=name.lower(), origin="t")
    session.add(co)
    await session.flush()
    session.add(
        SourceMapping(
            company_id=co.company_id, ats_provider="GREENHOUSE", board_identifier=board,
            verification_status=status,
        )
    )  # fmt: skip


async def test_verified_boards_are_activated_and_pending_ones_held(session):
    await mapping(session, "Good", "good", "VERIFIED")
    await mapping(session, "Maybe", "maybe", "PENDING")
    await session.commit()
    assert await activate_verified(session) == 1
    assert await hold_pending(session) == 1
    assert await activate_verified(session) == 0  # idempotent
    sources = await list_sources(session)
    assert [(s["company"], s["board"]) for s in sources] == [("Good", "good")]
    assert [(h["company"], h["status"]) for h in await held_mappings(session)] == [
        ("Maybe", "ON_HOLD")
    ]


async def test_sync_all_skips_held_boards_and_isolates_failures(session):
    await mapping(session, "Good", "good", "VERIFIED")
    await mapping(session, "Broken", "broken", "VERIFIED")
    await mapping(session, "Held", "held", "PENDING")
    await session.commit()
    await activate_verified(session)
    await hold_pending(session)
    await session.commit()
    seen = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req.url.path)
        if "broken" in req.url.path:
            return httpx.Response(500)
        return httpx.Response(200, json={"jobs": [JOB]})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    lines = {ln.source: ln for ln in await sync_all(session, client)}
    assert lines["Good (greenhouse)"].new_jobs == 1 and lines["Broken (greenhouse)"].error
    assert not any("held" in p for p in seen)  # a held board is never contacted
    assert len((await session.scalars(select(Job))).all()) == 1
    assert (
        await session.scalar(select(JobSource).where(JobSource.source_name.like("Held%")))
    ) is None
