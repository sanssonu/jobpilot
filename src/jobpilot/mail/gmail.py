"""Read the user's own Gmail, read-only, for one label.

* The only scope ever accepted is ``gmail.readonly``. A token with any other scope (one that could
  send, modify or delete mail) is refused before a single request is made.
* Only messages carrying the configured label are listed, so unrelated mail is never downloaded.
* Tokens live in a file the user created with ``scripts/gmail_login.py`` (mode 600). They are never
  logged, returned by a tool or placed in an error message.
"""

from __future__ import annotations

import base64
import json
import time
from dataclasses import dataclass
from pathlib import Path

import httpx

READONLY_SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://gmail.googleapis.com/gmail/v1/users/me"


class MailError(Exception):
    """A mailbox problem with a stable ``code``; the message never contains secrets."""

    def __init__(self, code: str, message: str = ""):
        super().__init__(f"{code}: {message}" if message else code)
        self.code = code


@dataclass
class MailMessage:
    gmail_id: str
    raw: bytes
    internal_date_ms: int


def build_query(label: str, days: int) -> str:
    safe = "".join(c for c in label if c.isalnum() or c in "-_")
    if not safe:
        raise MailError("BAD_LABEL", "label must be letters, digits, '-' or '_'")
    return f"label:{safe} newer_than:{int(days)}d"


def load_token(path: Path) -> dict:
    try:
        data = json.loads(path.read_text())
    except FileNotFoundError:
        raise MailError("NOT_CONNECTED", "run scripts/gmail_login.py first") from None
    except (OSError, ValueError):
        raise MailError("BAD_TOKEN_FILE") from None
    if not all(data.get(k) for k in ("client_id", "client_secret", "refresh_token")):
        raise MailError("BAD_TOKEN_FILE", "missing fields")
    scopes = set(data.get("scopes") or [])
    if scopes != {READONLY_SCOPE}:
        raise MailError("SCOPE_TOO_BROAD", "token must have only the gmail.readonly scope")
    return data


class GmailReader:
    def __init__(self, token_path: Path, client: httpx.AsyncClient):
        self._path, self._http = token_path, client
        self._access: str | None = None
        self._expires = 0.0

    async def _token(self) -> str:
        if self._access and time.time() < self._expires - 60:
            return self._access
        data = load_token(self._path)
        try:
            resp = await self._http.post(
                TOKEN_URL,
                data={
                    "client_id": data["client_id"],
                    "client_secret": data["client_secret"],
                    "refresh_token": data["refresh_token"],
                    "grant_type": "refresh_token",
                },
            )
        except httpx.HTTPError as exc:
            raise MailError("NETWORK", type(exc).__name__) from None
        if resp.status_code != 200:
            code = "AUTH_EXPIRED" if resp.status_code in (400, 401) else "AUTH_ERROR"
            raise MailError(code, "run scripts/gmail_login.py again")
        body = resp.json()
        self._access = body["access_token"]
        self._expires = time.time() + int(body.get("expires_in", 300))
        return self._access

    async def _get(self, path: str, params: dict) -> dict:
        headers = {"Authorization": f"Bearer {await self._token()}"}
        try:
            resp = await self._http.get(f"{API}/{path}", params=params, headers=headers)
        except httpx.HTTPError as exc:
            raise MailError("NETWORK", type(exc).__name__) from None
        if resp.status_code == 429:
            raise MailError("RATE_LIMITED")
        if resp.status_code in (401, 403):
            raise MailError("AUTH_ERROR", f"Gmail refused the request ({resp.status_code})")
        if resp.status_code != 200:
            raise MailError("HTTP_ERROR", str(resp.status_code))
        return resp.json()

    async def fetch(self, query: str, limit: int) -> list[MailMessage]:
        """Messages matching ``query`` (newest first from Gmail), at most ``limit``."""
        ids: list[str] = []
        page = None
        while len(ids) < limit:
            params = {"q": query, "maxResults": min(100, limit - len(ids))}
            if page:
                params["pageToken"] = page
            listing = await self._get("messages", params)
            ids += [m["id"] for m in listing.get("messages", [])]
            page = listing.get("nextPageToken")
            if not page:
                break
        out = []
        for gid in ids[:limit]:
            msg = await self._get(f"messages/{gid}", {"format": "raw"})
            raw = base64.urlsafe_b64decode(msg["raw"] + "=" * (-len(msg["raw"]) % 4))
            out.append(MailMessage(gid, raw, int(msg.get("internalDate", 0))))
        return out
