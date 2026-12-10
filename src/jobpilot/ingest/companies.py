from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jobpilot.db.models import Company, CompanyAlias, CompanyDomain, ReviewItem
from jobpilot.tracker.normalize import NOT_EMPLOYER_DOMAINS, _strip_suffix, normalize_company


async def find_company(
    session: AsyncSession, name: str | None, domain: str | None = None
) -> Company | None:
    """Look a company up by name (exact, then without legal suffixes), then by email domain.

    Only whole-name matches are used: the short split-off aliases ("aws", "ola") are for the user's
    own labels, and would be too loose for text read out of an email.
    """
    if name:
        norm = normalize_company(name)
        keys = {norm, _strip_suffix(norm)} - {""}
        found = await session.scalar(
            select(Company)
            .join(CompanyAlias)
            .where(CompanyAlias.alias_normalized.in_(keys))
            .limit(1)
        )
        if found:
            return found
    if domain and domain not in NOT_EMPLOYER_DOMAINS:
        return await session.scalar(
            select(Company).join(CompanyDomain).where(CompanyDomain.domain == domain)
        )
    return None


async def resolve_company(
    session: AsyncSession,
    name: str | None,
    domain: str | None = None,
    *,
    origin: str = "email",
    review: bool = False,
) -> tuple[Company | None, bool]:
    """(company, created). A new company is created from a name only.

    ``review`` queues a NEW_COMPANY item for the user. Use it when the name was *guessed* from an
    email's wording; a portal's own company field is reliable and needs no review.
    """
    existing = await find_company(session, name, domain)
    if existing or not name:
        return existing, False
    norm = normalize_company(name)
    if not norm:
        return None, False
    company = Company(canonical_name=name.strip(), normalized_name=norm, origin=origin)
    session.add(company)
    await session.flush()
    session.add(CompanyAlias(company_id=company.company_id, alias_normalized=norm, origin=origin))
    if domain and domain not in NOT_EMPLOYER_DOMAINS:
        await session.execute(
            insert(CompanyDomain)
            .values(company_id=company.company_id, domain=domain, origin=origin)
            .on_conflict_do_nothing(index_elements=["domain"])
        )
    if review:
        session.add(
            ReviewItem(
                kind="NEW_COMPANY",
                company_id=company.company_id,
                payload={"name": company.canonical_name, "domain": domain, "origin": origin},
            )
        )
    await session.flush()
    return company, True
