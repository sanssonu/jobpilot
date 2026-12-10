"""Find which public ATS board (Greenhouse, Lever, Ashby) belongs to each watchlist company.

Nothing is guessed silently. For every company we try a few likely board names; a board is only
*verified* automatically when the provider itself reports a company name equal to ours
(Greenhouse does). Lever and Ashby report no name, so an existing board there is only a
*candidate* that waits for the user to confirm. A board is never activated by this module.
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from urllib.parse import urlparse

import httpx
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jobpilot.db.models import (
    Application,
    Company,
    CompanyAlias,
    CompanyDomain,
    JobSource,
    SourceMapping,
)
from jobpilot.sources.fetch import ENDPOINTS, USER_AGENT, feed_url
from jobpilot.sources.models import SourceError
from jobpilot.tracker.normalize import NOT_EMPLOYER_DOMAINS, _strip_suffix, normalize_company

MAX_CANDIDATES = 4
PROVIDERS = ("GREENHOUSE", "LEVER", "ASHBY")
_BOARD_HOSTS = {  # a tracker link already on an ATS names the board directly
    "boards.greenhouse.io": "GREENHOUSE",
    "job-boards.greenhouse.io": "GREENHOUSE",
    "jobs.lever.co": "LEVER",
    "jobs.ashbyhq.com": "ASHBY",
}
_GH_BOARD = "https://boards-api.greenhouse.io/v1/boards/{board}"  # tiny: {"name": ...}
_LEVER_PROBE = "https://api.lever.co/v0/postings/{board}?mode=json&limit=1"


def board_from_link(url: str | None) -> tuple[str, str] | None:
    """('GREENHOUSE', 'acme') from https://job-boards.greenhouse.io/acme/jobs/1, else None."""
    if not url:
        return None
    parsed = urlparse(url)
    provider = _BOARD_HOSTS.get((parsed.hostname or "").lower())
    parts = [p for p in parsed.path.split("/") if p]
    if provider and parts and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,80}", parts[0]):
        return provider, parts[0]
    return None


def candidate_boards(names: list[str], domains: list[str]) -> list[str]:
    """Likely board names, best first: 'Hugging Face' -> huggingface, hugging-face."""
    out: list[str] = []
    for name in names:
        norm = _strip_suffix(normalize_company(name))
        if len(norm.replace(" ", "")) < 3:
            continue
        for cand in (norm.replace(" ", ""), norm.replace(" ", "-")):
            if cand not in out:
                out.append(cand)
    for domain in domains:
        label = domain.split(".")[0]
        if len(label) >= 3 and label not in out:
            out.append(label)
    return out[:MAX_CANDIDATES]


def names_agree(ours: str, theirs: str) -> bool:
    a, b = (_strip_suffix(normalize_company(x)) for x in (ours, theirs))
    return bool(a) and a.replace(" ", "") == b.replace(" ", "")


@dataclass
class Finding:
    company: str
    provider: str
    board: str
    status: str  # VERIFIED | PENDING
    evidence: dict


@dataclass
class DiscoveryReport:
    companies: int = 0
    probes: int = 0
    verified: list[Finding] = field(default_factory=list)
    pending: list[Finding] = field(default_factory=list)
    none_found: list[str] = field(default_factory=list)
    stopped: str | None = None


Sleep = Callable[[float], Awaitable[None]]


async def _probe(client: httpx.AsyncClient, provider: str, board: str) -> dict | None:
    """None when the board does not exist; else evidence. Raises SourceError('RATE_LIMITED')."""
    feed_url(provider, board)  # validates the board name before it goes into a URL
    url = {"GREENHOUSE": _GH_BOARD, "LEVER": _LEVER_PROBE}.get(provider, ENDPOINTS[provider])
    try:
        resp = await client.get(url.format(board=board))
    except httpx.HTTPError as exc:
        raise SourceError("NETWORK", type(exc).__name__) from None
    if resp.status_code == 404:
        return None
    if resp.status_code == 429:
        raise SourceError("RATE_LIMITED", http_status=429)
    if resp.status_code != 200:
        return None
    try:
        data = resp.json()
    except ValueError:
        return None
    if provider == "GREENHOUSE":
        return (
            {"reported_name": str(data.get("name", ""))[:100]} if isinstance(data, dict) else None
        )
    if provider == "LEVER":
        return {"reported_name": None} if isinstance(data, list) and data else None
    jobs = data.get("jobs") if isinstance(data, dict) else None
    return {"reported_name": None, "jobs": len(jobs)} if jobs else None


async def _names_and_domains(session: AsyncSession, company: Company):
    names = [company.canonical_name] + list(
        await session.scalars(
            select(CompanyAlias.alias_normalized).where(
                CompanyAlias.company_id == company.company_id
            )
        )
    )
    domains = [
        d
        for d in await session.scalars(
            select(CompanyDomain.domain).where(CompanyDomain.company_id == company.company_id)
        )
        if d not in NOT_EMPLOYER_DOMAINS
    ]
    links = await session.scalars(
        select(Application.job_link).where(Application.company_id == company.company_id)
    )
    return names, domains, [x for x in (board_from_link(link) for link in links) if x]


async def discover(
    session: AsyncSession,
    client: httpx.AsyncClient,
    *,
    only: list[str] | None = None,
    delay: float = 0.4,
    sleep: Sleep = asyncio.sleep,
    write: bool = True,
) -> DiscoveryReport:
    report = DiscoveryReport()
    q = select(Company).order_by(Company.canonical_name)
    done = set(await session.scalars(select(SourceMapping.company_id)))
    for company in await session.scalars(q):
        if company.company_id in done or (only and company.canonical_name not in only):
            continue
        report.companies += 1
        names, domains, from_links = await _names_and_domains(session, company)
        tries = [(p, b, "tracker link") for p, b in from_links]
        tries += [(p, b, "name guess") for b in candidate_boards(names, domains) for p in PROVIDERS]
        found: list[Finding] = []
        seen: set[tuple[str, str]] = set()
        for provider, board, how in tries:
            if (provider, board) in seen:
                continue
            seen.add((provider, board))
            report.probes += 1
            try:
                evidence = await _probe(client, provider, board)
            except SourceError as exc:
                if exc.code == "RATE_LIMITED":
                    report.stopped = f"{provider} rate-limited us; stopped early"
                    return report
                evidence = None
            await sleep(delay)
            if evidence is None:
                continue
            evidence["found_by"] = how
            reported = evidence.get("reported_name")
            if reported and names_agree(company.canonical_name, reported):
                status = "VERIFIED"
            elif how == "tracker link" and not reported:
                status = "VERIFIED"  # the user's own link points at that board
            else:
                status = "PENDING"
            found.append(Finding(company.canonical_name, provider, board, status, evidence))
            if status == "VERIFIED":
                break
        if not found:
            report.none_found.append(company.canonical_name)
            continue
        for f in found:
            (report.verified if f.status == "VERIFIED" else report.pending).append(f)
            if write:
                await session.execute(
                    insert(SourceMapping)
                    .values(
                        company_id=company.company_id,
                        ats_provider=f.provider,
                        board_identifier=f.board,
                        evidence=f.evidence,
                        verification_status=f.status,
                        verified_at=datetime.now(UTC) if f.status == "VERIFIED" else None,
                    )
                    .on_conflict_do_nothing(index_elements=["ats_provider", "board_identifier"])
                )
    await session.flush()
    return report


async def activate_mapping(session: AsyncSession, mapping_id) -> JobSource:
    """Turn a verified (or user-confirmed) mapping into a source the sync will read."""
    m = await session.get(SourceMapping, mapping_id)
    if m is None:
        raise ValueError("no such mapping")
    if m.source_id:
        raise ValueError("already active")
    url = feed_url(m.ats_provider, m.board_identifier).split("?")[0]
    src = JobSource(
        source_name=f"{(await session.get(Company, m.company_id)).canonical_name} "
        f"({m.ats_provider.lower()})",
        source_type="ATS_BOARD",
        company_id=m.company_id,
        base_url=url,
        ats_provider=m.ats_provider,
        connector_type=f"{m.ats_provider}_API",
        connector_config={"board": m.board_identifier},
        discovery_mode="API",
        access_policy="PUBLIC_API",
        status="PENDING",
    )
    session.add(src)
    await session.flush()
    m.source_id, m.verification_status, m.verified_at = src.source_id, "VERIFIED", datetime.now(UTC)
    await session.flush()
    return src


__all__ = ["USER_AGENT", "activate_mapping", "board_from_link", "candidate_boards", "discover"]
