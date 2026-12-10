from enum import StrEnum


class Stage(StrEnum):
    WISHLIST = "Wishlist"
    APPLIED = "Applied"
    SCREENING = "Screening"
    INTERVIEWING = "Interviewing"
    OFFER = "Offer"
    CLOSED = "Closed"


class ClosedReason(StrEnum):
    REJECTED = "Rejected"
    GHOSTED = "Ghosted"
    WITHDREW = "Withdrew"
    DECLINED_OFFER = "Declined offer"
    ACCEPTED_OFFER = "Accepted offer"


class ApplySource(StrEnum):
    """Where it came from: the workbook's Source list plus Instahyre and Glassdoor."""

    REFERRAL = "Referral"
    LINKEDIN = "LinkedIn"
    CAREERS_PAGE = "Careers page"
    RECRUITER = "Recruiter"
    NAUKRI = "Naukri"
    WELLFOUND = "Wellfound"
    INSTAHYRE = "Instahyre"
    GLASSDOOR = "Glassdoor"
    OTHER = "Other"


class ApplyChannel(StrEnum):
    LINKEDIN_EASY_APPLY = "LINKEDIN_EASY_APPLY"
    EXTERNAL_ATS = "EXTERNAL_ATS"
    COMPANY_CAREERS = "COMPANY_CAREERS"
    PORTAL = "PORTAL"
    UNKNOWN = "UNKNOWN"


class SourceType(StrEnum):
    ATS_BOARD = "ATS_BOARD"
    COMPANY_CAREER_PAGE = "COMPANY_CAREER_PAGE"
    PORTAL = "PORTAL"
    ALERT_EMAIL = "ALERT_EMAIL"


class SourceStatus(StrEnum):
    PENDING = "PENDING"
    VALIDATING = "VALIDATING"
    ACTIVE = "ACTIVE"
    NEEDS_REVIEW = "NEEDS_REVIEW"
    DEGRADED = "DEGRADED"
    BLOCKED = "BLOCKED"
    DISABLED = "DISABLED"


class JobStatus(StrEnum):
    ACTIVE = "ACTIVE"
    STALE = "STALE"
    CLOSED = "CLOSED"
    UNKNOWN = "UNKNOWN"
