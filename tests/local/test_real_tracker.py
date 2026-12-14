"""The spec's M2 acceptance check against the real workbook: 146 entries, 118 company labels,
legacy ids kept, no duplicate companies. Skipped when the workbook is not on this machine."""

import os
from pathlib import Path

import pytest
from sqlalchemy import func, select

from jobpilot.db.models import Application, Company
from jobpilot.tracker.importer import import_tracker

WORKBOOK = Path(os.environ.get("JOBPILOT_TRACKER", "")).expanduser()  # your own workbook


@pytest.mark.skipif(not WORKBOOK.is_file(), reason="set JOBPILOT_TRACKER to run this")
async def test_real_tracker_acceptance(session):
    report = await import_tracker(session, WORKBOOK)
    await session.commit()
    assert report.rows == 146
    assert await session.scalar(select(func.count()).select_from(Company)) == 118
    ids = set((await session.scalars(select(Application.legacy_tracker_id))).all())
    assert ids == {f"A-{i:03d}" for i in range(1, 147)}
    assert await session.scalar(select(func.count(func.distinct(Company.normalized_name)))) == 118
