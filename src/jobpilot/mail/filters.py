"""Turn the filters in jobpilot.config.yaml into a Gmail filter file (mailFilters.xml).

JobPilot never talks to Gmail to do this: the user imports the file themselves in Gmail
(Settings > Filters and Blocked Addresses > Import filters) and sees every filter first.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET

from jobpilot.config.user_config import FilterSpec, UserConfig

ATOM = "http://www.w3.org/2005/Atom"
APPS = "http://schemas.google.com/apps/2006"
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


class FilterError(ValueError):
    pass


def _phrase(text: str) -> str:
    if '"' in text or _CONTROL.search(text) or not text.strip():
        raise FilterError(f"subject phrase not allowed: {text!r}")
    return f'"{text.strip()}"'


def _criteria(spec: FilterSpec) -> dict[str, str]:
    words = []
    if spec.subject_any:
        words.append("subject:(" + " OR ".join(_phrase(p) for p in spec.subject_any) + ")")
    if spec.has_words.strip():
        words.append(spec.has_words.strip())
    out: dict[str, str] = {}
    if spec.from_:
        out["from"] = " OR ".join(spec.from_)
    if words:
        out["hasTheWord"] = " ".join(words)
    if not out:  # a filter with no criteria would label every email in the mailbox
        raise FilterError(
            f"filter {spec.name!r} needs at least one of: from, subject_any, has_words"
        )
    if spec.exclude_words.strip():
        out["doesNotHaveTheWord"] = spec.exclude_words.strip()
    for value in out.values():
        if _CONTROL.search(value):
            raise FilterError(f"filter {spec.name!r} contains control characters")
    return out


def build_filters_xml(cfg: UserConfig) -> str:
    if not cfg.filters:
        raise FilterError("no filters defined in the config")
    ET.register_namespace("", ATOM)
    ET.register_namespace("apps", APPS)
    feed = ET.Element(f"{{{ATOM}}}feed")
    ET.SubElement(feed, f"{{{ATOM}}}title").text = "Mail Filters"
    names = set()
    for spec in cfg.filters:
        if spec.name in names:
            raise FilterError(f"duplicate filter name {spec.name!r}")
        names.add(spec.name)
        props = {
            **_criteria(spec),
            "label": spec.label or cfg.gmail.label,
            "shouldArchive": spec.options.skip_inbox,
            "shouldMarkAsRead": spec.options.mark_read,
            "shouldNeverSpam": spec.options.never_spam,
            "shouldStar": spec.options.star,
            "shouldAlwaysMarkAsImportant": spec.options.important,
        }
        entry = ET.SubElement(feed, f"{{{ATOM}}}entry")
        ET.SubElement(entry, f"{{{ATOM}}}category", term="filter")
        ET.SubElement(entry, f"{{{ATOM}}}title").text = f"JobPilot: {spec.name}"
        ET.SubElement(entry, f"{{{ATOM}}}content")
        for key, value in props.items():
            if value is False:
                continue
            ET.SubElement(
                entry,
                f"{{{APPS}}}property",
                name=key,
                value="true" if value is True else str(value),
            )
    ET.indent(feed)
    return ET.tostring(feed, encoding="unicode", xml_declaration=True)
