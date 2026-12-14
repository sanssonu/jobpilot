"""Read the labelled Gmail messages and ingest them (safe to rerun: each email is ingested once).

.venv/bin/python scripts/ingest_gmail.py [--days 30]
"""

import argparse
import asyncio
from pathlib import Path

import httpx

from jobpilot.config.settings import get_settings
from jobpilot.config.user_config import SetupNeeded, require_config
from jobpilot.db.session import make_engine, make_session_factory
from jobpilot.mail.gmail import GmailReader, MailError
from jobpilot.mail.sync import sync_mailbox


async def main(days: int | None) -> int:
    cfg = get_settings()
    try:
        gmail = require_config().gmail
    except SetupNeeded as exc:
        print(exc)
        return 2
    engine = make_engine()
    try:
        async with httpx.AsyncClient(timeout=30) as http, make_session_factory(engine)() as s:
            reader = GmailReader(Path(cfg.gmail_token_path), http)
            report = await sync_mailbox(
                s, reader, label=gmail.label, days=days or gmail.lookback_days,
                limit=gmail.max_messages,
            )  # fmt: skip
    except MailError as exc:
        print("MAIL:", exc)
        return 2
    finally:
        await engine.dispose()
    for key, value in vars(report).items():
        if value and key not in ("not_ingested", "failed", "by_kind"):
            print(f"{key:24} {value}")
    for line in report.not_ingested:
        print("not ingested:", line)
    for line in report.failed:
        print("FAILED:", line)
    return 1 if report.failed else 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int)
    raise SystemExit(asyncio.run(main(ap.parse_args().days)))
