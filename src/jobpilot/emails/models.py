from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum

from pydantic import BaseModel, Field


class EmailKind(StrEnum):
    LINKEDIN_JOB_ALERT = "LINKEDIN_JOB_ALERT"
    LINKEDIN_SAVED_JOB = "LINKEDIN_SAVED_JOB"
    LINKEDIN_APPLICATION_CONFIRMATION = "LINKEDIN_APPLICATION_CONFIRMATION"
    LINKEDIN_RECRUITER_MESSAGE = "LINKEDIN_RECRUITER_MESSAGE"  # an InMail that names one job
    INSTAHYRE_RESUME_VIEWED = "INSTAHYRE_RESUME_VIEWED"  # a signal, not a job
    LINKEDIN_OTHER = "LINKEDIN_OTHER"  # a LinkedIn email whose template is not handled yet
    EXTERNAL_CONFIRMATION = "EXTERNAL_CONFIRMATION"  # a company / ATS "application received"
    UNKNOWN = "UNKNOWN"


class WorkMode(StrEnum):
    REMOTE = "REMOTE"
    HYBRID = "HYBRID"
    ONSITE = "ONSITE"
    UNKNOWN = "UNKNOWN"


class IncidentCode(StrEnum):
    SCHEMA_CHANGED = "SCHEMA_CHANGED"  # a known template, but no cards could be read
    UNHANDLED_TEMPLATE = "UNHANDLED_TEMPLATE"
    SENDER_MISMATCH = "SENDER_MISMATCH"  # LinkedIn headers on a non-LinkedIn sender
    UNKNOWN_EMAIL = "UNKNOWN_EMAIL"
    STATUS_UPDATE_NOT_SUPPORTED = "STATUS_UPDATE_NOT_SUPPORTED"
    CARD_SKIPPED = "CARD_SKIPPED"


class Incident(BaseModel):
    code: IncidentCode
    detail: str = ""


class JobCard(BaseModel):
    """One job as an email shows it. Emails carry no description: that is fetched elsewhere."""

    title: str
    company: str
    location: str = ""
    work_mode: WorkMode = WorkMode.UNKNOWN
    salary_text: str | None = None  # raw, e.g. "₹6M-₹10M / year"
    external_job_id: str | None = None  # LinkedIn numeric job id
    job_url: str | None = None  # canonical, tracking parameters removed
    easy_apply: bool = False
    applies_with_profile: bool = False
    actively_hiring: bool = False
    search_name: str | None = None  # the alert that produced it
    search_keywords: str | None = None
    search_geo_id: str | None = None
    saved_search_id: str | None = None
    extras: list[str] = Field(default_factory=list)  # lines we did not recognise


class ExternalConfirmation(BaseModel):
    company_name: str | None = None
    company_source: str | None = None  # body | subject | sender_name | sender_domain
    title: str | None = None
    application_id: str | None = None
    sender_domain: str | None = None
    ats_hint: str | None = None


class ParsedEmail(BaseModel):
    kind: EmailKind
    message_id: str | None = None
    received_at: datetime | None = None  # timezone-aware, as sent (UTC for these senders)
    sender: str | None = None
    subject: str | None = None
    cards: list[JobCard] = Field(default_factory=list)
    similar_cards: list[JobCard] = Field(default_factory=list)  # "similar jobs": ignored by default
    applied_on: date | None = None
    confirmation: ExternalConfirmation | None = None
    signal: dict | None = None  # portal notifications that are not jobs (counts, role only)
    incidents: list[Incident] = Field(default_factory=list)
