"""Company-name normalisation and the aliases / domains derived from the tracker."""

from __future__ import annotations

import re
from urllib.parse import urlparse

from jobpilot.emails.confirmation import _ATS_DOMAINS, registrable_domain

_LEGAL_SUFFIXES = {
    "inc", "incorporated", "ltd", "limited", "llc", "llp", "pvt", "private", "corp", "corporation",
    "plc", "gmbh", "ag", "bv", "sa", "co", "company", "group", "holdings", "technologies",
}  # fmt: skip
# Domains that name a platform, not an employer. They must never identify a company.
NOT_EMPLOYER_DOMAINS = set(_ATS_DOMAINS) | {
    "linkedin.com", "naukri.com", "indeed.com", "glassdoor.com", "instahyre.com", "wellfound.com",
    "notion.so", "notion.site", "github.io", "google.com.sg",
}  # fmt: skip


def normalize_company(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", name.lower()).strip()


def _strip_suffix(norm: str) -> str:
    words = norm.split()
    while len(words) > 1 and words[-1] in _LEGAL_SUFFIXES:
        words.pop()
    return " ".join(words)


def company_aliases(label: str) -> list[str]:
    """Normalised names a company label could be written as, most specific first.

    "Amazon / AWS" -> amazon aws, amazon, aws;  "Krutrim (Ola)" -> krutrim ola, krutrim, ola.
    """
    pieces = [label]
    base = re.sub(r"\([^)]*\)", " ", label)
    pieces.append(base)
    pieces += re.split(r"\s*/\s*", base)
    for inner in re.findall(r"\(([^)]*)\)", label):
        pieces += re.split(r"\s*/\s*", inner)
    out: list[str] = []
    for piece in pieces:
        norm = normalize_company(piece)
        for cand in (norm, _strip_suffix(norm)):
            if len(cand) >= 2 and cand not in out:
                out.append(cand)
    return out


def employer_domain(url: str | None) -> str | None:
    """Registrable domain of a careers URL, or None when it only points at a job platform."""
    if not url:
        return None
    host = urlparse(url if "//" in url else f"https://{url}").hostname
    domain = registrable_domain(f"x@{host}") if host else None
    return None if domain is None or domain in NOT_EMPLOYER_DOMAINS else domain
