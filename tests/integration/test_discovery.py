import httpx
from sqlalchemy import select

from jobpilot.db.models import Application, Company, CompanyAlias, JobSource, SourceMapping
from jobpilot.sources.discovery import activate_mapping, discover


async def no_sleep(_):
    return None


def world(boards: dict[str, object]):
    """A fake internet: URL substring -> JSON; anything else is a 404."""

    def handler(req: httpx.Request) -> httpx.Response:
        for key, body in boards.items():
            if key in str(req.url):
                return httpx.Response(200, json=body)
        return httpx.Response(404)

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


async def add_company(session, name, link=None):
    co = Company(canonical_name=name, normalized_name=name.lower(), origin="test")
    session.add(co)
    await session.flush()
    session.add(CompanyAlias(company_id=co.company_id, alias_normalized=name.lower(), origin="t"))
    if link:
        session.add(Application(company_id=co.company_id, job_link=link, stage="Wishlist"))
    await session.commit()
    return co


async def run(session, client, **kw):
    return await discover(session, client, sleep=no_sleep, **kw)


async def test_greenhouse_board_with_the_same_name_is_verified(session):
    await add_company(session, "Acme")
    rep = await run(session, world({"greenhouse.io/v1/boards/acme": {"name": "Acme"}}))
    assert [(f.provider, f.board, f.status) for f in rep.verified] == [
        ("GREENHOUSE", "acme", "VERIFIED")
    ]
    row = await session.scalar(select(SourceMapping))
    assert row.verification_status == "VERIFIED" and row.evidence["reported_name"] == "Acme"


async def test_a_board_with_another_company_name_is_not_trusted(session):
    await add_company(session, "Apple")
    rep = await run(
        session, world({"greenhouse.io/v1/boards/apple": {"name": "Applied Intuition"}})
    )
    assert rep.verified == [] and [f.status for f in rep.pending] == ["PENDING"]


async def test_lever_and_ashby_boards_wait_for_the_user(session):
    await add_company(session, "Globex")
    rep = await run(
        session,
        world(
            {"api.lever.co/v0/postings/globex": [{"id": "1"}], "job-board/globex": {"jobs": [1]}}
        ),
    )
    assert rep.verified == []
    assert {(f.provider, f.status) for f in rep.pending} == {
        ("LEVER", "PENDING"),
        ("ASHBY", "PENDING"),
    }


async def test_a_link_on_an_ats_in_the_tracker_names_the_board(session):
    await add_company(session, "Initech", "https://jobs.lever.co/initech-labs/123")
    rep = await run(session, world({"postings/initech-labs": [{"id": "1"}]}))
    assert [(f.provider, f.board, f.status) for f in rep.verified] == [
        ("LEVER", "initech-labs", "VERIFIED")
    ]


async def test_companies_without_a_board_are_reported_and_rerun_skips_known_ones(session):
    await add_company(session, "Acme")
    await add_company(session, "Nowhere")
    client = world({"greenhouse.io/v1/boards/acme": {"name": "Acme"}})
    first = await run(session, client)
    assert first.none_found == ["Nowhere"]
    again = await run(session, client)
    assert again.companies == 1  # Acme already mapped; only Nowhere is tried again


async def test_rate_limit_stops_the_run_without_hammering(session):
    await add_company(session, "Acme")
    limited = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(429)))
    rep = await run(session, limited)
    assert rep.stopped and rep.probes == 1


async def test_dry_run_writes_nothing(session):
    await add_company(session, "Acme")
    await run(session, world({"greenhouse.io/v1/boards/acme": {"name": "Acme"}}), write=False)
    assert await session.scalar(select(SourceMapping)) is None


async def test_activating_a_mapping_creates_a_source_once(session):
    await add_company(session, "Acme")
    await run(session, world({"greenhouse.io/v1/boards/acme": {"name": "Acme"}}))
    mapping = await session.scalar(select(SourceMapping))
    src = await activate_mapping(session, mapping.mapping_id)
    assert src.connector_config == {"board": "acme"} and src.access_policy == "PUBLIC_API"
    assert (
        await session.scalar(select(JobSource).where(JobSource.source_type == "ATS_BOARD"))
    ) is src
    try:
        await activate_mapping(session, mapping.mapping_id)
    except ValueError as exc:
        assert "already" in str(exc)
    else:
        raise AssertionError("second activation should fail")
