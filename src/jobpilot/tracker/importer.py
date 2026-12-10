"""One-time import of Job_Tracker.xlsx into the database (idempotent: rerunning changes nothing).

The workbook's IDs (A-001 ...) are kept as ``legacy_tracker_id``; internal ids are UUIDs. Several
rows for one company (one per market) become one company with several wishlist entries.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time
from pathlib import Path

import openpyxl
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jobpilot.db.enums import ApplySource, SourceStatus, SourceType, Stage
from jobpilot.db.models import (
    Application,
    Company,
    CompanyAlias,
    CompanyDomain,
    InterviewRound,
    JobSource,
)
from jobpilot.tracker.normalize import company_aliases, employer_domain, normalize_company

PORTALS = {  # alert-email sources: the user's own mailbox, never scraped
    "LinkedIn": "https://www.linkedin.com/jobs/",
    "Naukri": "https://www.naukri.com/",
    "Instahyre": "https://www.instahyre.com/",
    "Glassdoor": "https://www.glassdoor.com/",
}
_STAGES = {s.value for s in Stage}
_SOURCES = {s.value for s in ApplySource}


@dataclass
class ImportReport:
    rows: int = 0
    companies_created: int = 0
    companies_existing: int = 0
    applications_created: int = 0
    applications_existing: int = 0
    aliases_created: int = 0
    domains_created: int = 0
    sources_created: int = 0
    interview_rounds: int = 0
    warnings: list[str] = field(default_factory=list)


def _cell(row: dict, key: str):
    v = row.get(key)
    if isinstance(v, str):
        v = v.strip()
    return v if v not in ("", None) else None


def _as_dt(v) -> datetime | None:
    if isinstance(v, datetime):
        return v if v.tzinfo else v.replace(tzinfo=UTC)
    if isinstance(v, date):
        return datetime.combine(v, time.min, tzinfo=UTC)
    return None


def _as_date(v) -> date | None:
    if isinstance(v, datetime):
        return v.date()
    return v if isinstance(v, date) else None


def _rows(ws) -> list[dict]:
    it = ws.iter_rows(values_only=True)
    header = [str(h).strip() if h is not None else "" for h in next(it)]
    return [dict(zip(header, r, strict=False)) for r in it]


async def seed_portals(session: AsyncSession) -> int:
    """One alert-email source per portal. Safe to call repeatedly."""
    created = 0
    for name, url in PORTALS.items():
        stmt = (
            insert(JobSource)
            .values(
                source_name=f"{name} (alert emails)",
                source_type=SourceType.ALERT_EMAIL.value,
                base_url=url,
                discovery_mode="EMAIL_IMPORT",
                access_policy="USER_AUTHORIZED",
                status=SourceStatus.ACTIVE.value,
            )
            .on_conflict_do_nothing(constraint="uq_job_sources_type_url")
            .returning(JobSource.source_id)
        )
        created += 1 if (await session.execute(stmt)).first() else 0
    return created


async def import_tracker(session: AsyncSession, path: Path) -> ImportReport:
    wb = openpyxl.load_workbook(path, data_only=True)
    report = ImportReport()
    apps = [r for r in _rows(wb["Applications"]) if _cell(r, "Company")]
    report.rows = len(apps)

    company_ids: dict[str, object] = {}
    labels: dict[str, str] = {}  # normalized name -> first label seen
    for row in apps:
        label = str(_cell(row, "Company"))
        labels.setdefault(normalize_company(label), label)

    # A company's own name always wins an alias; derived aliases only fill what is left.
    alias_owner: dict[str, str] = {norm: norm for norm in labels}
    for norm, label in labels.items():
        for alias in company_aliases(label):
            if alias_owner.setdefault(alias, norm) != norm:
                owner_label = labels[alias_owner[alias]]
                report.warnings.append(
                    f"alias '{alias}' of '{label}' belongs to '{owner_label}': skipped"
                )
    # A domain or career URL shared by sibling companies belongs to the parent (shortest name).
    domain_owner: dict[str, str] = {}
    url_owner: dict[str, str] = {}
    for row in apps:
        norm = normalize_company(str(_cell(row, "Company")))
        url = _cell(row, "Job link")
        for table, key in (
            (domain_owner, employer_domain(url)),
            (url_owner, str(url) if url else None),
        ):
            if key and (key not in table or len(norm) < len(table[key])):
                table[key] = norm

    for row in apps:
        label = str(_cell(row, "Company"))
        norm = normalize_company(label)
        if norm not in company_ids:
            stmt = (
                insert(Company)
                .values(canonical_name=label, normalized_name=norm)
                .on_conflict_do_nothing(index_elements=["normalized_name"])
                .returning(Company.company_id)
            )
            res = (await session.execute(stmt)).first()
            if res:
                company_ids[norm] = res[0]
                report.companies_created += 1
            else:
                company_ids[norm] = (
                    await session.execute(
                        select(Company.company_id).where(Company.normalized_name == norm)
                    )
                ).scalar_one()
                report.companies_existing += 1
            for alias, owner in alias_owner.items():
                if owner != norm:
                    continue
                stmt = (
                    insert(CompanyAlias)
                    .values(company_id=company_ids[norm], alias_normalized=alias, origin="import")
                    .on_conflict_do_nothing(index_elements=["alias_normalized"])
                    .returning(CompanyAlias.alias_id)
                )
                report.aliases_created += 1 if (await session.execute(stmt)).first() else 0

        url = _cell(row, "Job link")
        for table, key in (
            (domain_owner, employer_domain(url)),
            (url_owner, str(url) if url else None),
        ):
            if key and (key not in table or len(norm) < len(table[key])):
                table[key] = norm

    for row in apps:
        label = str(_cell(row, "Company"))
        norm = normalize_company(label)
        if norm not in company_ids:
            stmt = (
                insert(Company)
                .values(canonical_name=label, normalized_name=norm)
                .on_conflict_do_nothing(index_elements=["normalized_name"])
                .returning(Company.company_id)
            )
            res = (await session.execute(stmt)).first()
            if res:
                company_ids[norm] = res[0]
                report.companies_created += 1
            else:
                company_ids[norm] = (
                    await session.execute(
                        select(Company.company_id).where(Company.normalized_name == norm)
                    )
                ).scalar_one()
                report.companies_existing += 1
            for alias in company_aliases(label):
                owner = alias_owner.setdefault(alias, norm)
                if owner != norm:
                    report.warnings.append(
                        f"alias '{alias}' of '{label}' already belongs to '{owner}': skipped"
                    )
                    continue
                stmt = (
                    insert(CompanyAlias)
                    .values(company_id=company_ids[norm], alias_normalized=alias, origin="import")
                    .on_conflict_do_nothing(index_elements=["alias_normalized"])
                    .returning(CompanyAlias.alias_id)
                )
                report.aliases_created += 1 if (await session.execute(stmt)).first() else 0

        url = _cell(row, "Job link")
        domain = employer_domain(url)
        if domain and domain_owner[domain] == norm:
            stmt = (
                insert(CompanyDomain)
                .values(company_id=company_ids[norm], domain=domain, origin="import")
                .on_conflict_do_nothing(index_elements=["domain"])
                .returning(CompanyDomain.domain_id)
            )
            report.domains_created += 1 if (await session.execute(stmt)).first() else 0

        if url and str(url).startswith("http") and url_owner[str(url)] == norm:
            stmt = (
                insert(JobSource)
                .values(
                    source_name=f"{label} careers",
                    source_type=SourceType.COMPANY_CAREER_PAGE.value,
                    company_id=company_ids[norm],
                    base_url=str(url),
                    discovery_mode="AUTO_DETECT",
                    access_policy="PUBLIC_READ_ONLY",
                    status=SourceStatus.PENDING.value,
                )
                .on_conflict_do_nothing(constraint="uq_job_sources_type_url")
                .returning(JobSource.source_id)
            )
            report.sources_created += 1 if (await session.execute(stmt)).first() else 0

        legacy = _cell(row, "ID")
        stage = _cell(row, "Stage") or Stage.WISHLIST.value
        if stage not in _STAGES:
            report.warnings.append(f"{legacy}: unknown stage '{stage}', imported as Wishlist")
            stage = Stage.WISHLIST.value
        source = _cell(row, "Source")
        if source and source not in _SOURCES:
            report.warnings.append(f"{legacy}: unknown source '{source}', imported as Other")
            source = ApplySource.OTHER.value
        stmt = (
            insert(Application)
            .values(
                legacy_tracker_id=legacy,
                company_id=company_ids[norm],
                role=_cell(row, "Role"),
                job_link=url,
                source=source,
                country=_cell(row, "Country"),
                location=_cell(row, "Location"),
                mode=_cell(row, "Mode"),
                stage=stage,
                closed_reason=_cell(row, "Closed reason"),
                applied_at=_as_dt(row.get("Applied on")),
                fit=_cell(row, "Fit"),
                excitement=int(v)
                if isinstance(v := _cell(row, "Excitement (1-5)"), (int, float))
                else None,
                resume_version=_cell(row, "Resume version"),
                contact=_cell(row, "Contact"),
                next_step=_cell(row, "Next step"),
                next_date=_as_date(row.get("Next date")),
                salary_range=_cell(row, "Salary range"),
                notice_period=_cell(row, "Notice period"),
                notes=_cell(row, "Notes"),
            )
            .on_conflict_do_nothing(index_elements=["legacy_tracker_id"])
            .returning(Application.application_id)
        )
        if (await session.execute(stmt)).first():
            report.applications_created += 1
        else:
            report.applications_existing += 1

    report.sources_created += await seed_portals(session)
    await _import_interviews(session, wb, report)
    return report


async def _import_interviews(session: AsyncSession, wb, report: ImportReport) -> None:
    if "Interview log" not in wb.sheetnames:
        return
    for row in _rows(wb["Interview log"]):
        legacy = _cell(row, "App ID")
        if not legacy:
            continue
        app_id = (
            await session.execute(
                select(Application.application_id).where(Application.legacy_tracker_id == legacy)
            )
        ).scalar_one_or_none()
        if app_id is None:
            report.warnings.append(f"interview round for unknown application '{legacy}': skipped")
            continue
        rnd = _cell(row, "Round #")
        score = _cell(row, "How it went (1-5)")
        session.add(
            InterviewRound(
                application_id=app_id,
                legacy_tracker_id=legacy,
                round_number=int(rnd) if isinstance(rnd, (int, float)) else None,
                round_type=_cell(row, "Round type"),
                round_date=_as_date(row.get("Date")),
                interviewer=_cell(row, "Interviewer"),
                questions=_cell(row, "Questions asked"),
                how_it_went=int(score) if isinstance(score, (int, float)) else None,
                outcome=_cell(row, "Outcome"),
                notes=_cell(row, "Learnings / prep for next time"),
            )
        )
        report.interview_rounds += 1
