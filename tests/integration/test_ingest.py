from pathlib import Path

import pytest
from sqlalchemy import func, select

from jobpilot.db.models import (
    Application,
    ApplicationEvent,
    Company,
    Job,
    JobSourceObservation,
    ProcessedEmail,
    ReviewItem,
)
from jobpilot.ingest import review
from jobpilot.ingest.pipeline import IngestReport, ingest_email, ingest_folder
from jobpilot.tracker.importer import seed_portals

from .mail import alert, card, company_confirmation, eml

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "emails"


@pytest.fixture
async def ready(session):
    await seed_portals(session)
    await session.commit()
    return session


async def ingest(session, *raws: bytes) -> IngestReport:
    report = IngestReport()
    for raw in raws:
        await ingest_email(session, raw, report)
        await session.commit()
    return report


async def count(session, model) -> int:
    return await session.scalar(select(func.count()).select_from(model))


def fx(name: str) -> bytes:
    return (FIXTURES / f"{name}.eml").read_bytes()


async def app_of(session, company: str) -> Application:
    return await session.scalar(
        select(Application)
        .join(Company)
        .where(Company.canonical_name == company, Application.stage != "Wishlist")
    )


async def test_alert_stores_jobs_and_observations(ready):
    report = await ingest(ready, fx("linkedin_alert_single"))
    assert report.jobs_created == 6 and report.ingested == 1
    assert await count(ready, Job) == 6 and await count(ready, JobSourceObservation) == 6
    obs = (await ready.scalars(select(JobSourceObservation))).first()
    assert (
        obs.source_job_url.startswith("https://www.linkedin.com/jobs/view/")
        and "?" not in obs.source_job_url
    )
    assert obs.search_name == "Generative AI Engineer"


async def test_companies_named_by_a_portal_need_no_review(ready):
    report = await ingest(
        ready, fx("linkedin_alert_batch"), fx("linkedin_application_confirmation")
    )
    assert report.companies_created > 5
    assert await count(ready, ReviewItem) == 0  # LinkedIn's own company field is reliable


async def test_rerunning_is_idempotent(ready):
    first = await ingest(ready, fx("linkedin_alert_single"), fx("linkedin_saved_job"))
    again = await ingest(ready, fx("linkedin_alert_single"), fx("linkedin_saved_job"))
    assert first.ingested == 2 and again.ingested == 0 and again.already_done == 2
    assert await count(ready, Job) == 11 and await count(ready, ProcessedEmail) == 2


async def test_overlapping_alerts_do_not_duplicate_jobs(ready):
    report = await ingest(ready, fx("linkedin_alert_single"), fx("linkedin_alert_batch"))
    assert report.jobs_seen_again == 2  # the two KPMG roles appear in both emails
    assert await count(ready, Job) == 6 + 10 - 2


async def test_saved_jobs_become_wishlist_entries_once(ready):
    report = await ingest(ready, fx("linkedin_saved_job"))
    assert report.wishlist_added == 5
    stages = (await ready.scalars(select(Application.stage))).all()
    assert stages == ["Wishlist"] * 5
    assert (await ingest(ready, fx("linkedin_saved_job"))).wishlist_added == 0


async def test_linkedin_confirmation_marks_the_job_applied(ready):
    await ingest(ready, fx("linkedin_application_confirmation"))
    app = await app_of(ready, "Tata Consultancy Services")
    assert (app.stage, app.apply_channel, app.verification_level) == (
        "Applied",
        "LINKEDIN_EASY_APPLY",
        "HIGH",
    )
    assert app.job_id is not None and app.applied_at.date().isoformat() == "2026-12-06"
    assert app.job_link == "https://www.linkedin.com/jobs/view/4495073628/"


async def test_confirmation_before_the_alert_links_when_the_job_arrives(ready):
    """The real order for external applications: company email first, portal alert next day."""
    await ingest(ready, fx("ust_ripplehire_confirmation"))
    app = await app_of(ready, "UST")
    assert (
        app.job_id is None
        and app.verification_level == "LOW"
        and app.external_application_id == "RH1234567"
    )
    report = await ingest(ready, fx("linkedin_alert_ai_engineer"))  # lists the same UST job
    assert report.linked_on_arrival == 1
    await ready.refresh(app)
    assert app.job_id is not None and app.verification_level == "HIGH"
    events = (
        await ready.scalars(
            select(ApplicationEvent.event_type).where(
                ApplicationEvent.application_id == app.application_id
            )
        )
    ).all()
    assert set(events) == {"CONFIRMATION_RECEIVED", "LINKED_TO_JOB"}


async def test_alert_before_the_confirmation_matches_directly(ready):
    await ingest(ready, fx("linkedin_alert_ai_engineer"))
    report = await ingest(ready, fx("ust_ripplehire_confirmation"))
    app = await app_of(ready, "UST")
    assert app.verification_level == "HIGH" and app.job_id is not None and report.review_items == 0


async def test_company_only_confirmation_asks_the_user(ready):
    await ingest(ready, fx("deshaw_confirmation"))
    app = await app_of(ready, "D. E. Shaw")
    assert app.stage == "Applied" and app.role is None and app.verification_level == "LOW"
    item = await ready.scalar(select(ReviewItem).where(ReviewItem.kind == "CONFIRM_MATCH"))
    assert item.status == "OPEN" and "no title" in item.payload["reason"]
    new_company = await ready.scalar(select(ReviewItem).where(ReviewItem.kind == "NEW_COMPANY"))
    assert new_company.payload["domain"] == "deshaw.com"


async def test_single_candidate_without_a_title_is_medium_and_needs_confirmation(ready):
    await ingest(ready, alert("a1", card("Data Engineer", "Acme", 111)))
    report = await ingest(ready, company_confirmation("c1", "Acme"))
    app = await app_of(ready, "Acme")
    assert app.verification_level == "MEDIUM" and app.job_id is None  # not linked on a guess
    assert report.review_items == 1
    item = await ready.scalar(select(ReviewItem).where(ReviewItem.kind == "CONFIRM_MATCH"))
    assert item.payload["candidates"][0]["title"] == "Data Engineer"


async def test_two_similar_titles_are_not_auto_linked(ready):
    await ingest(
        ready, alert("a1", card("ML Engineer", "Acme", 1), card("ML Engineers", "Acme", 2))
    )
    await ingest(ready, company_confirmation("c1", "Acme", "ML Engineer"))
    app = await app_of(ready, "Acme")
    assert app.job_id is None and app.verification_level == "LOW"
    assert (
        await ready.scalar(select(ReviewItem).where(ReviewItem.kind == "CONFIRM_MATCH")) is not None
    )


async def test_title_that_matches_nothing_is_recorded_without_a_link(ready):
    await ingest(ready, alert("a1", card("Data Engineer", "Acme", 111)))
    await ingest(ready, company_confirmation("c1", "Acme", "Office Manager"))
    app = await app_of(ready, "Acme")
    assert app.role == "Office Manager" and app.job_id is None and app.verification_level == "LOW"


async def test_same_application_confirmed_twice_is_one_application(ready):
    one = company_confirmation("c1", "Acme", "Data Engineer", app_id="AC-12345")
    two = company_confirmation("c2", "Acme", "Data Engineer", app_id="AC-12345")
    report = await ingest(ready, one, two)
    assert report.duplicates == 1
    assert await count(ready, Application) == 1


async def test_user_confirms_a_match(ready):
    await ingest(ready, alert("a1", card("Data Engineer", "Acme", 111)))
    await ingest(ready, company_confirmation("c1", "Acme"))
    item = await ready.scalar(select(ReviewItem).where(ReviewItem.kind == "CONFIRM_MATCH"))
    job = await ready.scalar(select(Job))
    app = await review.confirm_match(ready, item.item_id, job.job_id)
    await ready.commit()
    assert app.job_id == job.job_id and app.verification_level == "MANUAL"
    await ready.refresh(item)
    assert item.status == "RESOLVED"
    with pytest.raises(ValueError, match="already"):
        await review.confirm_match(ready, item.item_id, job.job_id)


async def test_user_cannot_link_a_job_from_another_company(ready):
    await ingest(
        ready, alert("a1", card("Data Engineer", "Acme", 111), card("Data Engineer", "Other", 222))
    )
    await ingest(ready, company_confirmation("c1", "Acme"))
    item = await ready.scalar(select(ReviewItem).where(ReviewItem.kind == "CONFIRM_MATCH"))
    other = await ready.scalar(select(Job).join(Company).where(Company.canonical_name == "Other"))
    with pytest.raises(ValueError, match="different company"):
        await review.confirm_match(ready, item.item_id, other.job_id)


async def test_user_names_the_role(ready):
    await ingest(ready, fx("deshaw_confirmation"))
    item = await ready.scalar(select(ReviewItem).where(ReviewItem.kind == "CONFIRM_MATCH"))
    app = await review.set_role(ready, item.item_id, "Applied AI Engineer")
    assert app.role == "Applied AI Engineer" and app.verification_level == "MANUAL"


async def test_unknown_email_is_not_recorded_so_it_can_be_retried(ready):
    raw = eml("Weekly newsletter", "Tips", "news@example.com", "n1")
    report = await ingest(ready, raw)
    assert report.ingested == 0 and report.not_ingested and await count(ready, ProcessedEmail) == 0


async def test_one_bad_email_does_not_stop_the_folder(ready, tmp_path, monkeypatch):
    for name in ("linkedin_alert_single", "deshaw_confirmation"):
        (tmp_path / f"{name}.eml").write_bytes(fx(name))
    (tmp_path / "garbage.eml").write_bytes(b"\xff\xfe not an email")
    from jobpilot.ingest import applications

    real = applications.record_external_confirmation

    async def boom(*a, **k):
        raise RuntimeError("simulated failure")

    monkeypatch.setattr(applications, "record_external_confirmation", boom)
    report = await ingest_folder(ready, tmp_path)
    assert report.ingested == 1 and len(report.failed) == 1 and "deshaw" in report.failed[0]
    assert await count(ready, Job) == 6  # the good email's work was kept
    monkeypatch.setattr(applications, "record_external_confirmation", real)
    retry = await ingest_folder(ready, tmp_path)  # the failed email is picked up on the next run
    assert retry.ingested == 1 and not retry.failed


async def test_user_gives_a_link_for_an_unknown_job_and_the_item_stays_open(ready):
    await ingest(ready, fx("deshaw_confirmation"))
    item = await ready.scalar(select(ReviewItem).where(ReviewItem.kind == "CONFIRM_MATCH"))
    app = await review.attach_job_link(
        ready, item.item_id, "https://www.linkedin.com/jobs/view/4445210318/?trackingId=abc"
    )
    assert app.job_link == "https://www.linkedin.com/jobs/view/4445210318/" and app.role is None
    await ready.refresh(item)
    assert item.status == "OPEN"  # still needs the role


async def test_a_link_to_a_known_job_links_the_confirmation(ready):
    await ingest(ready, alert("a1", card("Data Engineer", "Acme", 4445210318)))
    await ingest(ready, company_confirmation("c1", "Acme"))
    item = await ready.scalar(select(ReviewItem).where(ReviewItem.kind == "CONFIRM_MATCH"))
    app = await review.attach_job_link(
        ready, item.item_id, "https://www.linkedin.com/jobs/view/4445210318/"
    )
    assert app.job_id is not None and app.verification_level == "MANUAL"


async def test_attach_job_link_rejects_other_urls(ready):
    await ingest(ready, fx("deshaw_confirmation"))
    item = await ready.scalar(select(ReviewItem).where(ReviewItem.kind == "CONFIRM_MATCH"))
    with pytest.raises(ValueError, match="LinkedIn job link"):
        await review.attach_job_link(ready, item.item_id, "https://evil.example/jobs/view/1/")


async def test_recruiter_message_creates_a_job_that_a_later_confirmation_can_match(ready):
    r1 = await ingest(ready, fx("linkedin_recruiter_message"))
    assert r1.ingested == 1 and r1.jobs_created == 1
    job = await ready.scalar(select(Job).where(Job.original_title == "SDE-3, LLM Engineer"))
    obs = await ready.scalar(
        select(JobSourceObservation).where(JobSourceObservation.job_id == job.job_id)
    )
    assert obs.origin == "recruiter" and obs.external_job_id == "4499597316"
    again = await ingest(ready, fx("linkedin_recruiter_message"))
    assert again.already_done == 1 and again.jobs_created == 0

    await ingest(ready, fx("qure_confirmation"))
    item = await ready.scalar(select(ReviewItem).where(ReviewItem.kind == "CONFIRM_MATCH"))
    assert item.payload["level"] == "MEDIUM"  # a shortened title is offered, never auto-linked
    assert item.payload["candidates"][0]["job_id"] == str(job.job_id)
    app = await review.confirm_match(ready, item.item_id, job.job_id)
    assert app.job_id == job.job_id and app.verification_level == "MANUAL"


async def test_instahyre_signal_is_recorded_but_creates_no_job_or_application(ready):
    before = (await count(ready, Job), await count(ready, Application))
    report = await ingest(ready, fx("instahyre_resume_viewed"))
    assert report.signals == 1 and report.ingested == 1
    assert (await count(ready, Job), await count(ready, Application)) == before
    row = await ready.scalar(
        select(ProcessedEmail).where(ProcessedEmail.kind == "INSTAHYRE_RESUME_VIEWED")
    )
    assert row.summary["signal"]["role"].startswith("Lead Technical")
