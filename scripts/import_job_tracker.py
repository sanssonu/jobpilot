"""Import Job_Tracker.xlsx into the database (safe to rerun).

.venv/bin/python scripts/import_job_tracker.py /path/to/Job_Tracker.xlsx
"""

import asyncio
import sys
from pathlib import Path

from jobpilot.db.session import make_engine, make_session_factory
from jobpilot.tracker.importer import import_tracker


async def main(path: Path) -> int:
    engine = make_engine()
    async with make_session_factory(engine)() as session, session.begin():
        report = await import_tracker(session, path)
    await engine.dispose()
    for key, value in vars(report).items():
        if key != "warnings":
            print(f"{key:24} {value}")
    for w in report.warnings:
        print("warning:", w)
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    raise SystemExit(asyncio.run(main(Path(sys.argv[1]))))
