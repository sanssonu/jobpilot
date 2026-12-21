"""LinkedIn email parsers. They read the text/plain part, which is a clean card list:

Title / Company / Location / [salary] / [social proof] / [tags] / View job: <url>
---------------------------------------------------------
"""

from __future__ import annotations

import re
from datetime import date, datetime
from urllib.parse import parse_qs, urlparse

from jobpilot.emails.models import Incident, IncidentCode, JobCard, WorkMode
from jobpilot.emails.text import clean

_SEPARATOR = re.compile(r"^-{5,}$")
_URL = re.compile(r"https?://\S+")
_JOB_ID = re.compile(r"/jobs/view/(\d+)")
_SEARCH_ID = re.compile(r"/jobs/jam/manage/(\d+)")
_STRONG = re.compile(r"^<strong[^>]*>(.+?)</strong>$")
_BASED_ON = re.compile(r"alert for [“\"](.+?)[”\"]")
_WORK_MODE = re.compile(r"\s*\((on-?site|remote|hybrid)\)\s*$", re.I)
_SOCIAL = re.compile(r"^\d+\s+(connections?|company alum(?:ni|s)?|school alum(?:ni|s)?)$", re.I)
_SALARY = re.compile(r"^[₹$£€]\s?[\d.,]+\s?[KkMmLl]?\b.*(?:/\s?(?:year|yr|month|hour))?$")
_APPLIED_ON = re.compile(r"Applied on ([A-Za-z]+ \d{1,2}, \d{4})")

# Lines that end a card and are never part of one.
_RESET_PREFIXES = (
    "Apply now",
    "You have connections",
    "Ask them about",
    "Your other saved jobs",
    "New jobs from your other alerts",
    "Now, take these next steps",
    "Stand out",
    "Your application was sent",
    "Your saved job at",
    "Applied on",
    "Message",
    "Learn why",
    "You are receiving",
    "This email was intended",
    "Unsubscribe",
)
_HI = re.compile(r"^Hi [^,]+,$")


def canonical_job_url(url: str) -> tuple[str | None, str | None]:
    """(job id, canonical URL) from a LinkedIn tracking link. Tracking parameters are dropped."""
    m = _JOB_ID.search(urlparse(url).path)
    if not m:
        return None, None
    return m.group(1), f"https://www.linkedin.com/jobs/view/{m.group(1)}/"


def _work_mode(location: str) -> tuple[str, WorkMode]:
    m = _WORK_MODE.search(location)
    if not m:
        return location, WorkMode.UNKNOWN
    mode = m.group(1).lower().replace("-", "")
    return _WORK_MODE.sub("", location), {
        "onsite": WorkMode.ONSITE,
        "remote": WorkMode.REMOTE,
        "hybrid": WorkMode.HYBRID,
    }[mode]


def _card(lines: list[str], url: str, search: str | None) -> JobCard | None:
    if len(lines) < 3:
        return None
    job_id, job_url = canonical_job_url(url)
    location, mode = _work_mode(clean(lines[2]))
    card = JobCard(
        title=clean(lines[0]),
        company=clean(lines[1]),
        location=location,
        work_mode=mode,
        external_job_id=job_id,
        job_url=job_url,
        search_name=search,
    )
    for line in lines[3:]:
        low = line.lower()
        if _SOCIAL.match(line):
            continue
        if low == "easy apply":
            card.easy_apply = True
        elif low.startswith("apply with resume"):
            card.applies_with_profile = True
        elif "actively hiring" in low:
            card.actively_hiring = True
        elif _SALARY.match(line):
            card.salary_text = clean(line)
        else:
            card.extras.append(clean(line))
    return card


class CardResult:
    def __init__(self) -> None:
        self.cards: list[JobCard] = []
        self.similar: list[JobCard] = []
        self.incidents: list[Incident] = []
        self.search_names: list[str] = []


def read_cards(text: str) -> CardResult:
    """Walk the text line by line. A card ends at its ``View job:`` line."""
    out = CardResult()
    buf: list[str] = []
    search: str | None = None
    section: list[JobCard] = []
    similar = False
    for raw in text.splitlines():
        line = clean(raw)
        if not line:
            continue
        if _SEPARATOR.match(line) or _HI.match(line):
            buf = []
            continue
        if (m := _BASED_ON.search(line)) is not None:
            search = clean(m.group(1))
            out.search_names.append(search)
            buf = []
            continue
        if (m := _STRONG.match(line)) is not None:
            search = clean(re.sub(r"<[^>]+>", "", m.group(1)))
            out.search_names.append(search)
            section, buf = [], []
            continue
        if line.startswith("View similar jobs"):
            similar, buf = True, []
            continue
        if line.startswith(("See all jobs", "Edit alert", "Manage alerts", "Manage your")):
            url = _URL.search(raw)
            if url:
                _tag_section(section, url.group(0))
            buf = []
            continue
        if line.startswith("View job:"):
            url = _URL.search(raw)
            card = _card(buf, url.group(0) if url else "", search)
            if card is None:
                out.incidents.append(
                    Incident(code=IncidentCode.CARD_SKIPPED, detail=" | ".join(buf)[:160])
                )
            else:
                (out.similar if similar else out.cards).append(card)
                section.append(card)
            buf = []
            continue
        if line.startswith(_RESET_PREFIXES):
            buf = []
            continue
        buf.append(line)
    return out


def _tag_section(section: list[JobCard], url: str) -> None:
    parsed = urlparse(url)
    q = parse_qs(parsed.query)
    if (m := _SEARCH_ID.search(parsed.path)) is not None:
        for c in section:
            c.saved_search_id = m.group(1)
    if "keywords" in q:
        for c in section:
            c.search_keywords = clean(q["keywords"][0])
            c.search_geo_id = q.get("geoId", [None])[0]


def applied_date(text: str) -> date | None:
    m = _APPLIED_ON.search(text)
    if not m:
        return None
    try:
        return datetime.strptime(m.group(1), "%B %d, %Y").date()
    except ValueError:
        return None


_INMAIL_JOB = re.compile(
    r"opportunity (?:with|at) (?P<company>[^\[\n]{2,80}?)\s*(?:\[[^\]]*\])?\s*"
    r"for the (?:role|position) of (?P<title>[^\n\[]{3,120}?)\.?\s*"
    r"\[https?://(?:www\.)?linkedin\.com/(?:comm/)?jobs/view/(?P<id>\d+)",
    re.I,
)
_INMAIL_PLACE = re.compile(
    r"(?:role|position) (?:is )?based in (?P<place>[A-Z][\w ,]{2,60}?)\.", re.I
)
_INMAIL_MODE = re.compile(r"\b(hybrid|remote|on-?site)\b", re.I)


def read_recruiter_message(text: str) -> JobCard | None:
    """The one job a recruiter's InMail is about. Only the job is read: the recruiter's name and
    the free-text pitch are never stored, and nothing in the message is acted on."""
    m = _INMAIL_JOB.search(" ".join(text.split()))
    if m is None:
        return None
    job_id, url = canonical_job_url(f"https://www.linkedin.com/jobs/view/{m.group('id')}/")
    place = _INMAIL_PLACE.search(" ".join(text.split()))
    mode = _INMAIL_MODE.search(" ".join(text.split()))
    return JobCard(
        title=clean(m.group("title"))[:200],
        company=clean(m.group("company"))[:200],
        location=clean(place.group("place"))[:200] if place else "",
        work_mode={"hybrid": WorkMode.HYBRID, "remote": WorkMode.REMOTE}.get(
            mode.group(1).lower() if mode else "", WorkMode.ONSITE if mode else WorkMode.UNKNOWN
        ),
        external_job_id=job_id,
        job_url=url,
    )
