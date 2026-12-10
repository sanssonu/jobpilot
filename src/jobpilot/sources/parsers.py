"""Pure parsers: provider JSON in, ``RawJob`` list out. No network, so they are tested offline.

A payload whose shape is not the one documented raises ``SourceError("SCHEMA_CHANGED")`` instead
of returning an empty list, so a provider change is never mistaken for "no openings".
"""

from __future__ import annotations

import html
import re
from datetime import UTC, datetime

from jobpilot.sources.models import MAX_TEXT, RawJob, SourceError, clip

_TAGS = re.compile(r"<[^>]+>")
_BREAKS = re.compile(r"</(p|div|li|h[1-6]|br|ul|ol)>|<br\s*/?>", re.I)


def html_to_text(raw: str | None) -> str | None:
    if not raw:
        return None
    text = _TAGS.sub("", _BREAKS.sub("\n", html.unescape(raw)))
    text = re.sub(r"[ \t\xa0]+", " ", html.unescape(text))
    return re.sub(r"\n\s*\n+", "\n\n", text).strip()[:MAX_TEXT] or None


def _when(value: object) -> datetime | None:
    try:
        if isinstance(value, (int, float)):  # Lever: milliseconds since the epoch
            return datetime.fromtimestamp(value / 1000, UTC)
        if isinstance(value, str) and value:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
    except (ValueError, OverflowError, OSError):
        pass
    return None


def _mode(value: object) -> str:
    v = str(value or "").lower().replace("-", "").replace(" ", "")
    return {"remote": "REMOTE", "hybrid": "HYBRID", "onsite": "ONSITE"}.get(v, "UNKNOWN")


def _need(payload: object, kind: type, what: str):
    if not isinstance(payload, kind):
        raise SourceError("SCHEMA_CHANGED", f"{what}: expected {kind.__name__}")
    return payload


def parse_greenhouse(payload: object) -> list[RawJob]:
    jobs = _need(_need(payload, dict, "greenhouse").get("jobs"), list, "greenhouse jobs")
    out = []
    for j in jobs:
        if not (isinstance(j, dict) and j.get("id") and j.get("title") and j.get("absolute_url")):
            raise SourceError("SCHEMA_CHANGED", "greenhouse job without id, title or url")
        place = (j.get("location") or {}).get("name") or ""
        meta = {
            m.get("name"): m.get("value") for m in j.get("metadata") or [] if isinstance(m, dict)
        }
        depts = [d.get("name") for d in j.get("departments") or [] if isinstance(d, dict)]
        out.append(
            RawJob(
                external_id=str(j["id"]),
                title=clip(j["title"]),
                url=str(j["absolute_url"]),
                locations=[clip(p) for p in re.split(r"\s*\|\s*", place) if p.strip()],
                workplace=_mode(meta.get("Location Type")),
                department=clip(depts[0]) if depts else None,
                posted_at=_when(j.get("first_published") or j.get("updated_at")),
                description=html_to_text(j.get("content")),
            )
        )
    return out


def parse_lever(payload: object) -> list[RawJob]:
    jobs = _need(payload, list, "lever")
    out = []
    for j in jobs:
        if not (isinstance(j, dict) and j.get("id") and j.get("text") and j.get("hostedUrl")):
            raise SourceError("SCHEMA_CHANGED", "lever posting without id, text or url")
        cats = j.get("categories") or {}
        places = cats.get("allLocations") or ([cats["location"]] if cats.get("location") else [])
        desc = j.get("descriptionPlain") or ""
        extra = "\n\n".join(
            f"{x.get('text', '')}\n{html_to_text(x.get('content')) or ''}"
            for x in j.get("lists") or []
            if isinstance(x, dict)
        )
        out.append(
            RawJob(
                external_id=str(j["id"]),
                title=clip(j["text"]),
                url=str(j["hostedUrl"]),
                locations=[clip(p) for p in places],
                workplace=_mode(j.get("workplaceType")),
                department=clip(cats.get("team")) or None,
                posted_at=_when(j.get("createdAt")),
                description=(f"{desc}\n\n{extra}".strip()[:MAX_TEXT] or None),
            )
        )
    return out


def parse_ashby(payload: object) -> list[RawJob]:
    jobs = _need(_need(payload, dict, "ashby").get("jobs"), list, "ashby jobs")
    out = []
    for j in jobs:
        if not (isinstance(j, dict) and j.get("id") and j.get("title") and j.get("jobUrl")):
            raise SourceError("SCHEMA_CHANGED", "ashby job without id, title or url")
        if j.get("isListed") is False:
            continue
        places = [j.get("location")] + [
            s.get("location") for s in j.get("secondaryLocations") or [] if isinstance(s, dict)
        ]
        comp = j.get("compensation") or {}
        text = (j.get("descriptionPlain") or html_to_text(j.get("descriptionHtml")) or "")[
            :MAX_TEXT
        ] or None
        mode = _mode(j.get("workplaceType")) if j.get("workplaceType") else "UNKNOWN"
        if mode == "UNKNOWN" and j.get("isRemote"):
            mode = "REMOTE"
        out.append(
            RawJob(
                external_id=str(j["id"]),
                title=clip(j["title"]),
                url=str(j["jobUrl"]),
                locations=[clip(p) for p in places if p],
                workplace=mode,
                department=clip(j.get("department")) or None,
                posted_at=_when(j.get("publishedAt")),
                description=text,
                salary_text=clip(comp.get("compensationTierSummary")) or None,
            )
        )
    return out


PARSERS = {"GREENHOUSE": parse_greenhouse, "LEVER": parse_lever, "ASHBY": parse_ashby}
