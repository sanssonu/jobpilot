"""Health check: service version and database reachability. Returns compact structured data and
never includes the database URL or any secret."""

import asyncio

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from jobpilot import __version__
from jobpilot.config.settings import Settings


async def check_database(url: str, timeout: float = 3.0) -> dict:
    engine = create_async_engine(url, pool_pre_ping=False)
    try:
        async with asyncio.timeout(timeout):
            async with engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
        return {"status": "ok"}
    except Exception as exc:  # report the class only: messages can carry connection details
        return {"status": "unreachable", "error": type(exc).__name__}
    finally:
        await engine.dispose()


async def health(settings: Settings) -> dict:
    db = await check_database(settings.database_url)
    return {
        "service": "jobpilot",
        "version": __version__,
        "env": settings.app_env,
        "database": db,
        "status": "ok" if db["status"] == "ok" else "degraded",
    }
