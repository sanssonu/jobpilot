"""Database models. PostgreSQL is the system of record (the spreadsheet is import/export only).

Enumerated values are stored as text and checked in the database where a wrong value would hurt
(stage); the allowed values live in ``db/enums.py``.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from jobpilot.db.enums import Stage


class Base(DeclarativeBase):
    pass


def _pk() -> Mapped[uuid.UUID]:
    return mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )


def _now() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


# ---------------------------------------------------------------- companies


class Company(Base):
    __tablename__ = "companies"

    company_id: Mapped[uuid.UUID] = _pk()
    canonical_name: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_name: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    website_url: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    origin: Mapped[str] = mapped_column(
        Text, nullable=False, server_default="import"
    )  # import|email|manual
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = _now()

    aliases: Mapped[list[CompanyAlias]] = relationship(back_populates="company")
    domains: Mapped[list[CompanyDomain]] = relationship(back_populates="company")


class CompanyAlias(Base):
    """Other names an employer goes by ("D. E. Shaw group" -> D. E. Shaw), for matching emails."""

    __tablename__ = "company_aliases"

    alias_id: Mapped[uuid.UUID] = _pk()
    company_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("companies.company_id"), nullable=False
    )
    alias_normalized: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    origin: Mapped[str] = mapped_column(Text, nullable=False, server_default="import")
    company: Mapped[Company] = relationship(back_populates="aliases")


class CompanyDomain(Base):
    """Registrable email/web domains that identify a company (deshaw.com -> D. E. Shaw)."""

    __tablename__ = "company_domains"

    domain_id: Mapped[uuid.UUID] = _pk()
    company_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("companies.company_id"), nullable=False
    )
    domain: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    origin: Mapped[str] = mapped_column(Text, nullable=False, server_default="import")
    company: Mapped[Company] = relationship(back_populates="domains")


# ---------------------------------------------------------------- sources and runs


class JobSource(Base):
    __tablename__ = "job_sources"

    source_id: Mapped[uuid.UUID] = _pk()
    source_name: Mapped[str] = mapped_column(Text, nullable=False)
    source_type: Mapped[str] = mapped_column(Text, nullable=False)
    company_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("companies.company_id"))
    base_url: Mapped[str] = mapped_column(Text, nullable=False)
    resolved_url: Mapped[str | None] = mapped_column(Text)
    ats_provider: Mapped[str | None] = mapped_column(Text)
    connector_type: Mapped[str | None] = mapped_column(Text)
    # never put credentials here: secrets live in the secret store and are referenced by key
    connector_config: Mapped[dict] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    discovery_mode: Mapped[str] = mapped_column(Text, nullable=False)
    access_policy: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="PENDING")
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    consecutive_failures: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = _now()

    __table_args__ = (
        UniqueConstraint("source_type", "base_url", name="uq_job_sources_type_url"),
        Index("idx_sources_status", "status"),
        Index("idx_sources_company", "company_id"),
        Index("idx_sources_provider", "ats_provider"),
    )


class DiscoveryRun(Base):
    __tablename__ = "discovery_runs"

    discovery_run_id: Mapped[uuid.UUID] = _pk()
    status: Mapped[str] = mapped_column(Text, nullable=False)
    started_at: Mapped[datetime] = _now()
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    requested_by: Mapped[str | None] = mapped_column(Text)
    filters: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    summary: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))


class SourceRun(Base):
    __tablename__ = "source_runs"

    run_id: Mapped[uuid.UUID] = _pk()
    discovery_run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("discovery_runs.discovery_run_id")
    )
    source_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("job_sources.source_id"), nullable=False
    )
    started_at: Mapped[datetime] = _now()
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(Text, nullable=False)
    jobs_found: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    new_jobs: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    updated_jobs: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    closed_jobs: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    http_status: Mapped[int | None] = mapped_column(Integer)
    duration_ms: Mapped[int | None] = mapped_column(BigInteger)
    error_code: Mapped[str | None] = mapped_column(Text)
    error_message: Mapped[str | None] = mapped_column(Text)
    run_metadata: Mapped[dict] = mapped_column(
        "metadata", JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )


class SourceIncident(Base):
    __tablename__ = "source_incidents"

    incident_id: Mapped[uuid.UUID] = _pk()
    source_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("job_sources.source_id"), nullable=False
    )
    run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("source_runs.run_id"))
    incident_type: Mapped[str] = mapped_column(Text, nullable=False)
    severity: Mapped[str] = mapped_column(Text, nullable=False, server_default="WARNING")
    original_url: Mapped[str | None] = mapped_column(Text)
    destination_url: Mapped[str | None] = mapped_column(Text)
    observed_provider: Mapped[str | None] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    suggested_action: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="OPEN")
    created_at: Mapped[datetime] = _now()
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SourceMapping(Base):
    __tablename__ = "source_mappings"

    mapping_id: Mapped[uuid.UUID] = _pk()
    company_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("companies.company_id"), nullable=False
    )
    source_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("job_sources.source_id"))
    ats_provider: Mapped[str] = mapped_column(Text, nullable=False)
    board_identifier: Mapped[str] = mapped_column(Text, nullable=False)
    evidence: Mapped[dict] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    verification_status: Mapped[str] = mapped_column(Text, nullable=False, server_default="PENDING")
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _now()

    __table_args__ = (UniqueConstraint("ats_provider", "board_identifier"),)


class SourceChangeProposal(Base):
    __tablename__ = "source_change_proposals"

    proposal_id: Mapped[uuid.UUID] = _pk()
    source_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("job_sources.source_id"), nullable=False
    )
    proposed_change: Mapped[dict] = mapped_column(JSONB, nullable=False)
    evidence: Mapped[dict] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    validation_result: Mapped[dict | None] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="PENDING")
    proposed_at: Mapped[datetime] = _now()
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approved_by: Mapped[str | None] = mapped_column(Text)


# ---------------------------------------------------------------- jobs


class Job(Base):
    """One canonical job. Where it was seen lives in ``JobSourceObservation``."""

    __tablename__ = "jobs"

    job_id: Mapped[uuid.UUID] = _pk()
    company_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("companies.company_id"), nullable=False
    )
    canonical_title: Mapped[str] = mapped_column(Text, nullable=False)
    original_title: Mapped[str] = mapped_column(Text, nullable=False)
    description_text: Mapped[str | None] = mapped_column(Text)  # emails carry none; fetched later
    description_hash: Mapped[str | None] = mapped_column(Text)
    locations: Mapped[list] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    workplace_type: Mapped[str] = mapped_column(Text, nullable=False, server_default="UNKNOWN")
    salary_text: Mapped[str | None] = mapped_column(Text)
    salary_min: Mapped[Decimal | None] = mapped_column(Numeric)
    salary_max: Mapped[Decimal | None] = mapped_column(Numeric)
    salary_currency: Mapped[str | None] = mapped_column(Text)
    salary_period: Mapped[str | None] = mapped_column(Text)
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    first_seen_at: Mapped[datetime] = _now()
    last_seen_at: Mapped[datetime] = _now()
    application_url: Mapped[str | None] = mapped_column(Text)
    eligibility: Mapped[dict] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="ACTIVE")

    __table_args__ = (Index("idx_jobs_company_title", "company_id", "canonical_title"),)


class JobSourceObservation(Base):
    __tablename__ = "job_source_observations"

    observation_id: Mapped[uuid.UUID] = _pk()
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.job_id"), nullable=False)
    source_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("job_sources.source_id"), nullable=False
    )
    external_job_id: Mapped[str] = mapped_column(Text, nullable=False)
    source_job_url: Mapped[str | None] = mapped_column(Text)
    origin: Mapped[str] = mapped_column(
        Text, nullable=False, server_default="alert"
    )  # alert|saved|ats
    search_name: Mapped[str | None] = mapped_column(Text)
    saved_search_id: Mapped[str | None] = mapped_column(Text)
    message_id: Mapped[str | None] = mapped_column(Text)  # the email that surfaced it
    observed_at: Mapped[datetime] = _now()
    last_seen_at: Mapped[datetime] = _now()
    source_status: Mapped[str] = mapped_column(Text, nullable=False, server_default="ACTIVE")

    __table_args__ = (
        UniqueConstraint("source_id", "external_job_id", name="uq_observation_source_external"),
        Index("idx_observations_job", "job_id"),
    )


# ---------------------------------------------------------------- applications


class Application(Base):
    """An application, or a wishlist target (a company/market with no job yet)."""

    __tablename__ = "applications"

    application_id: Mapped[uuid.UUID] = _pk()
    legacy_tracker_id: Mapped[str | None] = mapped_column(Text, unique=True)  # A-001 ... A-146
    company_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("companies.company_id"), nullable=False
    )
    job_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("jobs.job_id"))
    role: Mapped[str | None] = mapped_column(Text)
    job_link: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str | None] = mapped_column(Text)
    apply_channel: Mapped[str | None] = mapped_column(Text)
    country: Mapped[str | None] = mapped_column(Text)
    location: Mapped[str | None] = mapped_column(Text)
    mode: Mapped[str | None] = mapped_column(Text)
    stage: Mapped[str] = mapped_column(Text, nullable=False, server_default=Stage.WISHLIST.value)
    closed_reason: Mapped[str | None] = mapped_column(Text)
    applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    external_application_id: Mapped[str | None] = mapped_column(Text)  # e.g. RippleHire RH...
    fit: Mapped[str | None] = mapped_column(Text)
    excitement: Mapped[int | None] = mapped_column(Integer)
    resume_version: Mapped[str | None] = mapped_column(Text)
    contact: Mapped[str | None] = mapped_column(Text)
    next_step: Mapped[str | None] = mapped_column(Text)
    next_date: Mapped[date | None] = mapped_column(Date)
    salary_range: Mapped[str | None] = mapped_column(Text)
    notice_period: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    answers_hash: Mapped[str | None] = mapped_column(Text)
    submission_status: Mapped[str | None] = mapped_column(Text)
    verification_level: Mapped[str | None] = mapped_column(Text)  # HIGH | MEDIUM | LOW | MANUAL
    idempotency_key: Mapped[str | None] = mapped_column(Text, unique=True)
    created_at: Mapped[datetime] = _now()
    last_updated: Mapped[datetime] = _now()

    events: Mapped[list[ApplicationEvent]] = relationship(back_populates="application")

    __table_args__ = (
        CheckConstraint(
            "stage IN ('Wishlist','Applied','Screening','Interviewing','Offer','Closed')",
            name="ck_applications_stage",
        ),
        Index("idx_applications_company", "company_id"),
        Index("idx_applications_stage", "stage"),
        Index("idx_applications_job", "job_id"),
    )


class ApplicationEvent(Base):
    """Append-only audit trail (a database trigger rejects UPDATE and DELETE)."""

    __tablename__ = "application_events"

    event_id: Mapped[uuid.UUID] = _pk()
    application_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("applications.application_id"), nullable=False
    )
    event_type: Mapped[str] = mapped_column(Text, nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    evidence_ref: Mapped[str | None] = mapped_column(
        Text
    )  # e.g. the confirmation email's Message-ID
    actor: Mapped[str] = mapped_column(Text, nullable=False, server_default="system")
    created_at: Mapped[datetime] = _now()
    application: Mapped[Application] = relationship(back_populates="events")

    __table_args__ = (Index("idx_events_application", "application_id", "created_at"),)


class InterviewRound(Base):
    __tablename__ = "interview_rounds"

    round_id: Mapped[uuid.UUID] = _pk()
    application_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("applications.application_id"), nullable=False
    )
    legacy_tracker_id: Mapped[str | None] = mapped_column(Text)
    round_number: Mapped[int | None] = mapped_column(Integer)
    round_type: Mapped[str | None] = mapped_column(Text)
    round_date: Mapped[date | None] = mapped_column(Date)
    interviewer: Mapped[str | None] = mapped_column(Text)
    questions: Mapped[str | None] = mapped_column(Text)
    how_it_went: Mapped[int | None] = mapped_column(Integer)  # 1-5, as in the workbook
    outcome: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)  # "Learnings / prep for next time"
    created_at: Mapped[datetime] = _now()


class ProcessedEmail(Base):
    """Idempotency ledger: an email is ingested once, however many times it is dropped in."""

    __tablename__ = "processed_emails"

    message_id: Mapped[str] = mapped_column(Text, primary_key=True)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    processed_at: Mapped[datetime] = _now()
    summary: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))


class ReviewItem(Base):
    """Something only the user can settle: an uncertain confirmation match, a new company."""

    __tablename__ = "review_items"

    item_id: Mapped[uuid.UUID] = _pk()
    kind: Mapped[str] = mapped_column(Text, nullable=False)  # CONFIRM_MATCH | NEW_COMPANY
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="OPEN")
    application_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("applications.application_id")
    )
    company_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("companies.company_id"))
    message_id: Mapped[str | None] = mapped_column(Text)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    resolution: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = _now()
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint("status IN ('OPEN','RESOLVED','DISMISSED')", name="ck_review_status"),
        Index("idx_review_open", "status", "kind"),
    )
