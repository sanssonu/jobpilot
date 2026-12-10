from datetime import date

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from jobpilot.db.models import (
    Application,
    ApplicationEvent,
    Company,
    CompanyAlias,
    CompanyDomain,
    InterviewRound,
    JobSource,
)
from jobpilot.tracker.importer import import_tracker

from .helpers import make_workbook, row


async def count(session, model) -> int:
    return await session.scalar(select(func.count()).select_from(model))


@pytest.fixture
def workbook(tmp_path):
    rows = [
        row(1, "Acme", "India", "https://careers.acme.example/jobs"),
        row(2, "Acme", "Canada", "https://careers.acme.example/jobs"),
        row(3, "Beta Labs (Research)", "USA", "https://beta.example/careers"),
        row(4, "Amazon / AWS", "India", "https://www.amazon.jobs"),
        row(5, "Gamma", "India", "https://boards.greenhouse.io/gamma"),
    ]
    return make_workbook(tmp_path / "tracker.xlsx", rows)


async def test_import_counts_and_legacy_ids(session, workbook):
    report = await import_tracker(session, workbook)
    await session.commit()
    assert (report.rows, report.companies_created, report.applications_created) == (5, 4, 5)
    ids = (
        await session.scalars(
            select(Application.legacy_tracker_id).order_by(Application.legacy_tracker_id)
        )
    ).all()
    assert ids == ["A-001", "A-002", "A-003", "A-004", "A-005"]  # original ids preserved


async def test_one_company_for_several_markets(session, workbook):
    await import_tracker(session, workbook)
    await session.commit()
    acme = (await session.scalars(select(Company).where(Company.normalized_name == "acme"))).one()
    markets = (
        await session.scalars(
            select(Application.country).where(Application.company_id == acme.company_id)
        )
    ).all()
    assert sorted(markets) == ["Canada", "India"]


async def test_import_is_idempotent(session, workbook):
    await import_tracker(session, workbook)
    await session.commit()
    again = await import_tracker(session, workbook)
    await session.commit()
    assert (again.companies_created, again.applications_created, again.sources_created) == (0, 0, 0)
    assert again.applications_existing == 5
    assert await count(session, Company) == 4 and await count(session, Application) == 5


async def test_aliases_and_domains_for_matching_emails(session, workbook):
    await import_tracker(session, workbook)
    await session.commit()
    aliases = set((await session.scalars(select(CompanyAlias.alias_normalized))).all())
    assert {"amazon", "aws", "beta labs", "research"} <= aliases
    domains = set((await session.scalars(select(CompanyDomain.domain))).all())
    assert "acme.example" in domains and "amazon.jobs" in domains
    assert not any("greenhouse" in d for d in domains)  # an ATS domain never names an employer


async def test_own_name_beats_a_derived_alias(session, tmp_path):
    rows = [row(1, "Meta (Superintelligence Labs)"), row(2, "Meta")]
    report = await import_tracker(session, make_workbook(tmp_path / "t.xlsx", rows))
    await session.commit()
    owner = await session.scalar(
        select(Company.canonical_name)
        .join(CompanyAlias)
        .where(CompanyAlias.alias_normalized == "meta")
    )
    assert owner == "Meta"  # not the first row that happened to mention it
    assert any("'meta'" in w for w in report.warnings)


async def test_shared_domain_and_url_belong_to_the_parent(session, tmp_path):
    url = "https://careers.big.example/"
    rows = [row(1, "Big Research", url=url), row(2, "Big", url=url)]
    await import_tracker(session, make_workbook(tmp_path / "t.xlsx", rows))
    await session.commit()
    owner = await session.scalar(select(Company.canonical_name).join(CompanyDomain))
    assert owner == "Big"
    sources = (await session.scalars(select(JobSource).where(JobSource.base_url == url))).all()
    assert len(sources) == 1


async def test_portal_alert_sources_are_seeded(session, workbook):
    await import_tracker(session, workbook)
    await session.commit()
    names = set(
        (
            await session.scalars(
                select(JobSource.source_name).where(JobSource.source_type == "ALERT_EMAIL")
            )
        ).all()
    )
    assert names == {
        f"{p} (alert emails)" for p in ("LinkedIn", "Naukri", "Instahyre", "Glassdoor")
    }


async def test_unknown_stage_and_source_are_reported_not_fatal(session, tmp_path):
    rows = [row(1, "Acme", Stage="Dreaming", Source="Carrier pigeon")]
    report = await import_tracker(session, make_workbook(tmp_path / "t.xlsx", rows))
    await session.commit()
    app = (await session.scalars(select(Application))).one()
    assert (app.stage, app.source) == ("Wishlist", "Other")
    assert len(report.warnings) == 2


async def test_interview_rounds_link_to_applications(session, tmp_path):
    rows = [row(1, "Acme", Stage="Interviewing")]
    rounds = [
        {
            "App ID": "A-001", "Round #": 1, "Round type": "Coding", "Date": date(2026, 12, 20),
            "How it went (1-5)": 4, "Outcome": "Passed", "Learnings / prep for next time": "graphs",
        },
        {"App ID": "A-999", "Round #": 1},
    ]  # fmt: skip
    report = await import_tracker(session, make_workbook(tmp_path / "t.xlsx", rows, rounds))
    await session.commit()
    r = (await session.scalars(select(InterviewRound))).one()
    assert (r.round_type, r.how_it_went, r.outcome, r.notes) == ("Coding", 4, "Passed", "graphs")
    assert any("A-999" in w for w in report.warnings)


async def test_stage_check_constraint(session, workbook):
    await import_tracker(session, workbook)
    await session.commit()
    with pytest.raises(IntegrityError):
        await session.execute(
            text("UPDATE applications SET stage='Maybe' WHERE legacy_tracker_id='A-001'")
        )
    await session.rollback()


async def test_application_events_are_append_only(session, workbook):
    await import_tracker(session, workbook)
    app = (await session.scalars(select(Application).limit(1))).one()
    session.add(
        ApplicationEvent(application_id=app.application_id, event_type="NOTE", payload={"x": 1})
    )
    await session.commit()
    for sql in ("UPDATE application_events SET event_type='X'", "DELETE FROM application_events"):
        with pytest.raises(DBAPIError, match="append-only"):
            await session.execute(text(sql))
        await session.rollback()
    assert await count(session, ApplicationEvent) == 1
