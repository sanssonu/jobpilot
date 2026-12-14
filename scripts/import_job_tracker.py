"""Import Job_Tracker.xlsx into the database (safe to rerun).

.venv/bin/python scripts/import_job_tracker.py [/path/to/Job_Tracker.xlsx]
(default: watchlist.tracker_path from the config)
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
    if len(sys.argv) > 2:
        raise SystemExit(__doc__)
    if len(sys.argv) == 2:
        target = Path(sys.argv[1])
    else:
        from jobpilot.config.user_config import load_config

        configured = load_config().watchlist.tracker_path
        if not configured:
            raise SystemExit("Pass a path, or set watchlist.tracker_path in the config.")
        target = Path(configured).expanduser()
    raise SystemExit(asyncio.run(main(target)))
