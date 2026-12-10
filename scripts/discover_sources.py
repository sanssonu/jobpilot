"""Find public ATS boards (Greenhouse, Lever, Ashby) for the watchlist companies.

.venv/bin/python scripts/discover_sources.py            # try every company not yet mapped
.venv/bin/python scripts/discover_sources.py --dry-run  # same, but write nothing
Nothing is activated here: verified boards are activated with scripts/sync_sources.py --activate.
"""

import argparse
import asyncio

from jobpilot.db.session import make_engine, make_session_factory
from jobpilot.sources.discovery import discover
from jobpilot.sources.fetch import make_client


async def main(dry: bool) -> None:
    engine = make_engine()
    async with make_client() as client, make_session_factory(engine)() as s:
        rep = await discover(s, client, write=not dry)
        await s.commit()
    print(f"companies tried: {rep.companies}   requests: {rep.probes}")
    if rep.stopped:
        print("STOPPED:", rep.stopped)
    print(f"\nVERIFIED ({len(rep.verified)})")
    for f in rep.verified:
        print(f"  {f.company[:30]:30} {f.provider:10} {f.board}")
    print(f"\nNEEDS YOUR CHECK ({len(rep.pending)})")
    for f in rep.pending:
        name = f.evidence.get("reported_name") or "(provider reports no name)"
        print(f"  {f.company[:30]:30} {f.provider:10} {f.board:24} {name}")
    print(f"\nNO PUBLIC BOARD FOUND ({len(rep.none_found)})")
    print("  " + ", ".join(rep.none_found))
    await engine.dispose()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    asyncio.run(main(ap.parse_args().dry_run))
