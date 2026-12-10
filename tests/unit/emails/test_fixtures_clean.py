"""Fixtures are committed, so they must hold no personal data."""

from pathlib import Path

import pytest

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "emails"
FORBIDDEN = [
    "sonakshi", "bhardwaj", "analyttica", "gmail", "iiit", "shubhangi", "knowshubhangi",
    "savedsearchid", "midtoken", "otptoken", "trackingid", "lipi",
]  # fmt: skip


@pytest.mark.parametrize("path", sorted(FIXTURES.glob("*.eml")), ids=lambda p: p.name)
def test_no_personal_data_in_fixture(path):
    text = path.read_text(errors="ignore").lower()
    leaked = [s for s in FORBIDDEN if s in text]
    assert not leaked, f"{path.name} contains {leaked}; rerun scripts/make_fixtures.py"


def test_fixtures_exist():
    assert len(list(FIXTURES.glob("*.eml"))) >= 7
