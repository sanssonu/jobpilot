import httpx
import pytest
from sqlalchemy import select

from jobpilot.db.models import (
    Company,
    Job,
    JobSource,
    JobSourceObservation,
    SourceIncident,
    SourceRun,
)
from jobpilot.sources.sync import DEGRADE_AFTER, sync_source

from .test_sources_parsers_data import GH


def client(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def ok(jobs):
    return client(lambda req: httpx.Response(200, json={"jobs": jobs}))


@pytest.fixture
async def source(session):
    co = Company(canonical_name="Acme", normalized_name="acme", origin="test")
    session.add(co)
    await session.flush()
    src = JobSource(
        source_name="Acme (greenhouse)",
        source_type="ATS_BOARD",
        company_id=co.company_id,
        base_url="https://boards-api.greenhouse.io/v1/boards/acme/jobs",
        ats_provider="GREENHOUSE",
        connector_type="GREENHOUSE_API",
        connector_config={"board": "acme"},
        discovery_mode="API",
        access_policy="PUBLIC_API",
    )
    session.add(src)
    await session.commit()
    return src


def gh(i, title="Applied AI Engineer"):
    return {**GH, "id": i, "title": title, "absolute_url": f"https://x.example/{i}"}


async def test_first_sync_stores_jobs_and_activates_the_source(session, source):
    run = await sync_source(session, source, ok([gh(1), gh(2, "Data Scientist")]))
    assert (run.status, run.jobs_found, run.new_jobs) == ("SUCCESS", 2, 2)
    assert source.status == "ACTIVE" and source.last_success_at is not None
    jobs = (await session.scalars(select(Job))).all()
    assert {j.original_title for j in jobs} == {"Applied AI Engineer", "Data Scientist"}
    assert all(j.description_text and j.description_hash for j in jobs)


async def test_second_sync_is_idempotent_and_detects_changes(session, source):
    await sync_source(session, source, ok([gh(1)]))
    again = await sync_source(session, source, ok([gh(1)]))
    assert (again.new_jobs, again.updated_jobs, again.closed_jobs) == (0, 0, 0)
    changed = await sync_source(session, source, ok([gh(1, "Principal AI Engineer")]))
    assert changed.updated_jobs == 1
    assert len((await session.scalars(select(Job))).all()) == 1


async def test_a_job_that_leaves_the_feed_is_closed_and_can_return(session, source):
    await sync_source(session, source, ok([gh(1), gh(2)]))
    run = await sync_source(session, source, ok([gh(1)]))
    assert run.closed_jobs == 1
    closed = await session.scalar(select(Job).where(Job.status == "CLOSED"))
    assert closed is not None
    await sync_source(session, source, ok([gh(1), gh(2)]))
    assert await session.scalar(select(Job).where(Job.status == "CLOSED")) is None


async def test_an_empty_feed_after_a_full_one_closes_nothing(session, source):
    await sync_source(session, source, ok([gh(1)]))
    run = await sync_source(session, source, ok([]))
    assert run.status == "FAILED" and run.error_code == "EMPTY_FEED"
    assert (await session.scalar(select(Job))).status == "ACTIVE"


async def test_repeated_failures_degrade_the_source_with_one_incident(session, source):
    bad = client(lambda req: httpx.Response(500))
    for _ in range(DEGRADE_AFTER + 2):
        await sync_source(session, source, bad)
    assert source.status == "DEGRADED"
    incidents = (await session.scalars(select(SourceIncident))).all()
    assert len(incidents) == 1 and incidents[0].incident_type == "HTTP_ERROR"
    await sync_source(session, source, ok([gh(1)]))
    assert source.status == "ACTIVE" and source.consecutive_failures == 0


async def test_unknown_board_needs_review_and_a_changed_shape_is_flagged(session, source):
    await sync_source(session, source, client(lambda r: httpx.Response(404)))
    assert source.status == "NEEDS_REVIEW"
    source.status = "ACTIVE"
    run = await sync_source(session, source, client(lambda r: httpx.Response(200, json={"x": 1})))
    assert run.error_code == "SCHEMA_CHANGED" and source.status == "DEGRADED"


async def test_a_source_without_a_board_fails_cleanly(session, source):
    source.connector_config = {}
    run = await sync_source(session, source, ok([gh(1)]))
    assert run.error_code == "NOT_CONFIGURED"
    assert (await session.scalars(select(SourceRun))).all()
    assert (await session.scalars(select(JobSourceObservation))).all() == []
