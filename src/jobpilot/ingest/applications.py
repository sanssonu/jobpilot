"""Applications from emails, and matching an external confirmation to a job.

Confidence levels for a confirmation that names the company but not (reliably) the job:

* HIGH    one known job at that company has a title that matches clearly -> linked automatically
* MEDIUM  no title, exactly one candidate job -> recorded, the user confirms the link
* LOW     several candidates, or none, or a title that matches nothing -> recorded, user decides

A wrong link would mark the wrong job as applied and break duplicate protection, so only HIGH
links itself. Every case still records that an application happened.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, time

from rapidfuzz import fuzz
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jobpilot.db.models import Application, ApplicationEvent, Job, ReviewItem
from jobpilot.emails.models import JobCard, ParsedEmail
from jobpilot.ingest.companies import resolve_company
from jobpilot.ingest.jobs import normalize_title

APPLIED_STAGES = ("Applied", "Screening", "Interviewing", "Offer", "Closed")
HIGH_SCORE = 88  # token-sort ratio between the confirmation title and a job title
MARGIN = 5  # the best candidate must beat the runner-up by this much
LINK_SCORE = 90  # when a job arrives later and an unlinked application is waiting for it


@dataclass
class Match:
    level: str
    job: Job | None = None
    candidates: list[dict] = field(default_factory=list)
    reason: str = ""


@dataclass
class Outcome:
    application: Application | None = None
    level: str | None = None
    created: bool = False
    updated: bool = False
    duplicate: bool = False
    company_created: bool = False
    review_items: int = 0


def add_event(
    session: AsyncSession, app: Application, kind: str, payload: dict, evidence: str | None
) -> None:
    session.add(
        ApplicationEvent(
            application_id=app.application_id,
            event_type=kind,
            payload=payload,
            evidence_ref=evidence,
        )
    )


def _when(parsed: ParsedEmail) -> datetime:
    if parsed.received_at:
        return parsed.received_at
    if parsed.applied_on:
        return datetime.combine(parsed.applied_on, time.min, tzinfo=UTC)
    return datetime.now(UTC)


async def application_for_job(session: AsyncSession, job_id) -> Application | None:
    return await session.scalar(select(Application).where(Application.job_id == job_id).limit(1))


async def ensure_wishlist(
    session: AsyncSession, job: Job, card: JobCard, message_id: str | None
) -> bool:
    """A job the user saved on a portal becomes a wishlist entry (once)."""
    if await application_for_job(session, job.job_id):
        return False
    app = Application(
        company_id=job.company_id,
        job_id=job.job_id,
        role=job.original_title,
        job_link=job.application_url,
        source="LinkedIn",
        location=card.location or None,
        stage="Wishlist",
        idempotency_key=f"job:{job.job_id}",
    )
    session.add(app)
    await session.flush()
    add_event(session, app, "WISHLISTED", {"origin": "saved job"}, message_id)
    return True


async def record_linkedin_application(
    session: AsyncSession, job: Job, card: JobCard, parsed: ParsedEmail, message_id: str | None
) -> Outcome:
    """LinkedIn's own "your application was sent" email: the job is known exactly."""
    app = await application_for_job(session, job.job_id)
    when = _when(parsed)
    if app is not None and app.stage in APPLIED_STAGES:
        add_event(session, app, "DUPLICATE_CONFIRMATION", {}, message_id)
        return Outcome(app, app.verification_level, duplicate=True)
    created = app is None
    if app is None:
        app = Application(
            company_id=job.company_id,
            job_id=job.job_id,
            role=job.original_title,
            job_link=job.application_url,
            location=card.location or None,
            idempotency_key=f"job:{job.job_id}",
        )
        session.add(app)
    app.source = "LinkedIn"
    app.apply_channel = "LINKEDIN_EASY_APPLY"
    app.stage = "Applied"
    app.applied_at = when
    app.verification_level = "HIGH"
    app.submission_status = "SUBMITTED_VERIFIED"
    app.last_updated = datetime.now(UTC)
    await session.flush()
    add_event(session, app, "APPLIED_VERIFIED", {"via": "LinkedIn confirmation"}, message_id)
    return Outcome(app, "HIGH", created=created, updated=not created)


async def _unapplied_jobs(session: AsyncSession, company_id) -> list[Job]:
    applied = select(Application.job_id).where(
        Application.job_id.is_not(None), Application.stage.in_(APPLIED_STAGES)
    )
    return list(
        await session.scalars(
            select(Job).where(Job.company_id == company_id, Job.job_id.not_in(applied))
        )
    )


def _score(title: str, job: Job) -> float:
    return fuzz.token_sort_ratio(normalize_title(title), normalize_title(job.original_title))


async def match_confirmation(session: AsyncSession, company_id, title: str | None) -> Match:
    jobs = await _unapplied_jobs(session, company_id)
    if not title:
        info = [{"job_id": str(j.job_id), "title": j.original_title} for j in jobs[:5]]
        if len(jobs) == 1:
            return Match("MEDIUM", jobs[0], info, "no title in the email; one candidate job")
        reason = "no title in the email; " + (
            "several candidate jobs" if jobs else "no job seen at this company"
        )
        return Match("LOW", None, info, reason)
    scored = sorted(((_score(title, j), j) for j in jobs), key=lambda x: -x[0])
    info = [
        {"job_id": str(j.job_id), "title": j.original_title, "score": round(s)}
        for s, j in scored[:3]
    ]
    if scored and scored[0][0] >= HIGH_SCORE:
        runner_up = scored[1][0] if len(scored) > 1 else 0
        if scored[0][0] - runner_up >= MARGIN:
            return Match("HIGH", scored[0][1], info, f"title matches ({round(scored[0][0])})")
        return Match("LOW", None, info, "two jobs match the title about equally")
    # a shortened title ("SDE - III, LLM" for "SDE-3, LLM Engineer"): never linked on its own
    inside = [
        j for _, j in scored
        if fuzz.token_set_ratio(normalize_title(title), normalize_title(j.original_title)) >= 95
    ]  # fmt: skip
    if len(inside) == 1:
        return Match(
            "MEDIUM", inside[0], info, "the email's title is contained in this job's title"
        )
    return Match("LOW", None, info, "no job seen at this company with that title yet")


async def record_external_confirmation(
    session: AsyncSession, parsed: ParsedEmail, message_id: str | None
) -> Outcome:
    conf = parsed.confirmation
    company, company_created = await resolve_company(
        session, conf.company_name, conf.sender_domain, origin="email", review=True
    )
    if company is None:  # nothing to attach it to: report, do not guess
        session.add(
            ReviewItem(
                kind="CONFIRM_MATCH",
                message_id=message_id,
                payload={"reason": "company unknown", "sender_domain": conf.sender_domain},
            )
        )
        return Outcome(review_items=1)
    outcome = Outcome(company_created=company_created)

    if conf.application_id:  # the same application confirmed twice
        dup = await session.scalar(
            select(Application).where(
                Application.company_id == company.company_id,
                Application.external_application_id == conf.application_id,
            )
        )
        if dup:
            add_event(session, dup, "DUPLICATE_CONFIRMATION", {}, message_id)
            return Outcome(dup, dup.verification_level, duplicate=True)

    match = await match_confirmation(session, company.company_id, conf.title)
    when = _when(parsed)
    app = await application_for_job(session, match.job.job_id) if match.level == "HIGH" else None
    created = app is None
    if app is None:
        app = Application(company_id=company.company_id, idempotency_key=f"msg:{message_id}")
        session.add(app)
    if match.level == "HIGH":
        app.job_id = match.job.job_id
        app.job_link = match.job.application_url
    app.role = app.role or conf.title or (match.job.original_title if match.job else None)
    app.apply_channel = "EXTERNAL_ATS" if conf.ats_hint else "COMPANY_CAREERS"
    app.stage = "Applied"
    app.applied_at = when
    app.external_application_id = conf.application_id
    app.verification_level = match.level
    app.submission_status = "SUBMITTED_VERIFIED"
    app.last_updated = datetime.now(UTC)
    await session.flush()
    add_event(
        session, app, "CONFIRMATION_RECEIVED",
        {"level": match.level, "reason": match.reason, "ats": conf.ats_hint}, message_id,
    )  # fmt: skip
    outcome.application, outcome.level, outcome.created, outcome.updated = (
        app,
        match.level,
        created,
        not created,
    )

    needs_user = match.level == "MEDIUM" or (
        match.level == "LOW" and (not conf.title or len(match.candidates) > 1)
    )
    if needs_user:
        payload = {
            "level": match.level,
            "reason": match.reason,
            "title": conf.title,
            "candidates": match.candidates,
        }
        session.add(
            ReviewItem(
                kind="CONFIRM_MATCH",
                application_id=app.application_id,
                company_id=company.company_id,
                message_id=message_id,
                payload=payload,
            )
        )
        outcome.review_items = 1
    await session.flush()
    return outcome


async def link_pending_applications(session: AsyncSession, job: Job) -> Application | None:
    """A new job arrived: an application recorded earlier without a job may belong to it.

    This is the usual order for external applications: the company's confirmation email comes
    first, and the portal alert that lists the job comes the next morning.
    """
    waiting = list(
        await session.scalars(
            select(Application).where(
                Application.company_id == job.company_id,
                Application.job_id.is_(None),
                Application.stage == "Applied",
                Application.role.is_not(None),
            )
        )
    )
    good = [a for a in waiting if _score(a.role, job) >= LINK_SCORE]
    if len(good) != 1:
        return None  # none, or ambiguous: leave it for the user
    app = good[0]
    app.job_id, app.job_link = job.job_id, job.application_url
    app.verification_level = "HIGH"
    app.last_updated = datetime.now(UTC)
    add_event(
        session,
        app,
        "LINKED_TO_JOB",
        {"job_id": str(job.job_id), "how": "title match on arrival"},
        None,
    )
    for item in await session.scalars(
        select(ReviewItem).where(
            ReviewItem.application_id == app.application_id, ReviewItem.status == "OPEN"
        )
    ):
        item.status, item.resolved_at = "RESOLVED", datetime.now(UTC)
        item.resolution = {"auto": True, "job_id": str(job.job_id)}
    await session.flush()
    return app
