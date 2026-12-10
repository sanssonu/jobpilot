"""What every ATS connector returns: one neutral shape, whatever the provider."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime

MAX_TEXT = 20_000  # job text is untrusted input: stored as data, capped, never executed
MAX_FIELD = 300


class SourceError(Exception):
    """A board could not be read. ``code`` is stable so incidents can be grouped."""

    def __init__(self, code: str, message: str = "", http_status: int | None = None):
        super().__init__(f"{code}: {message}" if message else code)
        self.code, self.http_status = code, http_status


@dataclass
class RawJob:
    external_id: str
    title: str
    url: str
    locations: list[str] = field(default_factory=list)
    workplace: str = "UNKNOWN"  # REMOTE | HYBRID | ONSITE | UNKNOWN
    department: str | None = None
    posted_at: datetime | None = None
    description: str | None = None
    salary_text: str | None = None

    @property
    def description_hash(self) -> str | None:
        return hashlib.sha256(self.description.encode()).hexdigest() if self.description else None


def clip(value: object, limit: int = MAX_FIELD) -> str:
    return " ".join(str(value or "").split())[:limit]
