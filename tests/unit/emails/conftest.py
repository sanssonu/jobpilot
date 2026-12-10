from pathlib import Path

import pytest

from jobpilot.emails import parse_email

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "emails"


@pytest.fixture(scope="session")
def fx():
    """parse a fixture by name: fx("linkedin_saved_job")"""

    def _parse(name: str, **kw):
        return parse_email(FIXTURES / f"{name}.eml", **kw)

    return _parse
