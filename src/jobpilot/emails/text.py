"""Small text helpers shared by the parsers."""

from __future__ import annotations

import re
from html import unescape
from html.parser import HTMLParser

MAX_FIELD = 200
_INVISIBLE = dict.fromkeys(map(ord, "​‌‍⁠﻿"), None)
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def clean(s: str) -> str:
    """Remove invisible characters, normalise whitespace and cap the length."""
    s = _CONTROL.sub("", s.translate(_INVISIBLE).replace("\xa0", " "))
    return re.sub(r"\s+", " ", s).strip()[:MAX_FIELD]


class _Stripper(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.out: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._skip += 1
        elif tag in ("br", "p", "div", "tr", "li", "h1", "h2", "h3", "table"):
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self._skip:
            self._skip -= 1
        elif tag in ("p", "div", "tr", "li", "h1", "h2", "h3", "table"):
            self.out.append("\n")

    def handle_data(self, data):
        if not self._skip:
            self.out.append(data)


def html_to_text(html: str) -> str:
    p = _Stripper()
    p.feed(html)
    p.close()
    return unescape("".join(p.out))
