"""Show what is still to do before JobPilot works. Same checklist as the `setup_status` tool.

.venv/bin/python scripts/setup_check.py
"""

import asyncio

from jobpilot.config.settings import get_settings
from jobpilot.config.setup import setup_status
from jobpilot.mcp_server.health import check_database


async def main() -> None:
    settings = get_settings()
    db = (await check_database(settings.database_url))["status"] == "ok"
    result = setup_status(settings, db)
    for c in result["checks"]:
        print(f"[{c['status']:6}] {c['title']}")
        if "how" in c:
            print(f"         -> {c['how']}")
    print("\nREADY" if result["ready"] else f"\nNOT READY: {', '.join(result['blocking'])}")


if __name__ == "__main__":
    asyncio.run(main())
