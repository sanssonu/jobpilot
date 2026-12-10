"""Ingest the emails in var/inbox into the database (safe to rerun: each email is ingested once).

.venv/bin/python scripts/ingest_inbox.py [folder]
"""

import asyncio
import sys
from pathlib import Path

from jobpilot.db.session import make_engine, make_session_factory
from jobpilot.ingest.pipeline import ingest_folder

DEFAULT = Path(__file__).resolve().parents[1] / "var" / "inbox"


async def main(folder: Path) -> int:
    engine = make_engine()
    async with make_session_factory(engine)() as session:
        report = await ingest_folder(session, folder)
    await engine.dispose()
    for key, value in vars(report).items():
        if value and key not in ("not_ingested", "failed", "by_kind"):
            print(f"{key:24} {value}")
    for kind, n in report.by_kind.items():
        print(f"  {kind:36} {n}")
    for line in report.not_ingested:
        print("not ingested:", line)
    for line in report.failed:
        print("FAILED:", line)
    return 1 if report.failed else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main(Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT)))
