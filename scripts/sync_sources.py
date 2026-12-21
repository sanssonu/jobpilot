"""Activate verified ATS boards and sync them.

.venv/bin/python scripts/sync_sources.py --activate --hold-pending   # first time
.venv/bin/python scripts/sync_sources.py                             # daily
.venv/bin/python scripts/sync_sources.py --only stripe               # one company
"""

import argparse
import asyncio

from jobpilot.db.session import make_engine, make_session_factory
from jobpilot.sources.fetch import make_client
from jobpilot.sources.service import activate_verified, hold_pending, sync_all


async def main(args: argparse.Namespace) -> int:
    engine = make_engine()
    async with make_client() as client, make_session_factory(engine)() as s:
        if args.activate:
            print(f"activated {await activate_verified(s)} verified boards")
        if args.hold_pending:
            print(f"put {await hold_pending(s)} unconfirmed boards on hold")
        await s.commit()
        lines = await sync_all(s, client, args.only)
    print(f"\n{'source':32} {'status':8} {'found':>6} {'new':>6} {'upd':>5} {'closed':>6}")
    for ln in lines:
        extra = f"  {ln.error}" if ln.error else ""
        print(
            f"{ln.source[:32]:32} {ln.status:8} {ln.jobs_found:6} {ln.new_jobs:6} "
            f"{ln.updated_jobs:5} {ln.closed_jobs:6}{extra}"
        )
    print(f"\ntotal new jobs: {sum(ln.new_jobs for ln in lines)}")
    await engine.dispose()
    return 1 if any(ln.status != "SUCCESS" for ln in lines) else 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--activate", action="store_true")
    ap.add_argument("--hold-pending", action="store_true")
    ap.add_argument("--only")
    raise SystemExit(asyncio.run(main(ap.parse_args())))
