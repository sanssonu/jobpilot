"""Fetch one public job-board feed. Only these three documented, public endpoints are used:
no login, no cookies, no scraping of career pages."""

from __future__ import annotations

import re

import httpx

from jobpilot.sources.models import SourceError
from jobpilot.sources.parsers import PARSERS

_SLUG = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}$")
USER_AGENT = "jobpilot/0.1 (personal job-search tool)"

ENDPOINTS = {
    "GREENHOUSE": "https://boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true",
    "LEVER": "https://api.lever.co/v0/postings/{board}?mode=json",
    "ASHBY": "https://api.ashbyhq.com/posting-api/job-board/{board}?includeCompensation=true",
}


def feed_url(provider: str, board: str) -> str:
    if provider not in ENDPOINTS:
        raise SourceError("UNSUPPORTED_PROVIDER", provider)
    if not _SLUG.match(board):  # the board name goes into a URL: allow only a plain slug
        raise SourceError("BAD_BOARD", "board identifier is not a plain slug")
    return ENDPOINTS[provider].format(board=board)


def make_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        timeout=httpx.Timeout(20.0),
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        follow_redirects=False,
        limits=httpx.Limits(max_connections=4),
    )


async def fetch_board(client: httpx.AsyncClient, provider: str, board: str):
    """Return (raw jobs, http status). Raises SourceError with a stable code on any failure."""
    url = feed_url(provider, board)
    try:
        resp = await client.get(url)
    except httpx.TimeoutException:
        raise SourceError("TIMEOUT") from None
    except httpx.HTTPError as exc:
        raise SourceError("NETWORK", type(exc).__name__) from None
    if resp.status_code == 404:
        raise SourceError("BOARD_NOT_FOUND", http_status=404)
    if resp.status_code == 429:
        raise SourceError("RATE_LIMITED", http_status=429)
    if resp.status_code != 200:
        raise SourceError("HTTP_ERROR", http_status=resp.status_code)
    try:
        payload = resp.json()
    except ValueError:
        raise SourceError("SCHEMA_CHANGED", "not JSON", 200) from None
    return PARSERS[provider](payload), resp.status_code
