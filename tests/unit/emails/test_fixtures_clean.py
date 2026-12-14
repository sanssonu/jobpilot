"""Fixtures are committed, so they must hold no personal data.

Generic checks always run. If you keep var/private_terms.txt (git-ignored; see
scripts/make_fixtures.py) its patterns are checked too, so your own name can never be committed.
"""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
FIXTURES = ROOT / "tests" / "fixtures" / "emails"
GENERIC = ["gmail", "savedsearchid", "midtoken", "otptoken", "trackingid", "lipi"]


def private_patterns() -> list[re.Pattern]:
    f = ROOT / "var" / "private_terms.txt"
    if not f.exists():
        return []
    return [
        re.compile(line.split("=>", 1)[0].strip(), re.I)
        for line in f.read_text().splitlines()
        if "=>" in line and not line.lstrip().startswith("#")
    ]


@pytest.mark.parametrize("path", sorted(FIXTURES.glob("*.eml")), ids=lambda p: p.name)
def test_no_personal_data_in_fixture(path):
    text = path.read_text(errors="ignore")
    leaked = [s for s in GENERIC if s in text.lower()]
    leaked += [p.pattern for p in private_patterns() if p.search(text)]
    assert not leaked, f"{path.name} contains {leaked}; rerun scripts/make_fixtures.py"


def test_fixtures_exist():
    assert len(list(FIXTURES.glob("*.eml"))) >= 7
