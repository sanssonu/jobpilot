"""Database fixtures. Tests run against their own database (``jobpilot_test``) created from the
Alembic migrations, so they can never touch real data. They are skipped when Postgres is down."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
import pytest_asyncio
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

from jobpilot.config.settings import Settings

ROOT = Path(__file__).resolve().parents[1]
TEST_DB = "jobpilot_test"


def _admin_url() -> str:
    return Settings(_env_file=None).database_url


def _test_url() -> str:
    return make_url(_admin_url()).set(database=TEST_DB).render_as_string(hide_password=False)


async def _create_database() -> None:
    engine = create_async_engine(_admin_url(), isolation_level="AUTOCOMMIT")
    async with engine.connect() as conn:
        exists = await conn.scalar(
            text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": TEST_DB}
        )
        if not exists:
            await conn.execute(text(f'CREATE DATABASE "{TEST_DB}"'))
    await engine.dispose()


@pytest.fixture(scope="session")
def db_url() -> str:
    try:
        asyncio.run(_create_database())
    except Exception as exc:  # no Postgres: database tests are skipped, not failed
        pytest.skip(f"PostgreSQL not reachable ({type(exc).__name__}); run `docker compose up -d`")
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", _test_url())
    command.upgrade(cfg, "head")
    return _test_url()


@pytest_asyncio.fixture
async def session(db_url):
    engine = create_async_engine(db_url)
    async with engine.begin() as conn:  # start every test from empty tables
        names = (
            await conn.scalars(
                text(
                    "SELECT tablename FROM pg_tables "
                    "WHERE schemaname='public' AND tablename <> 'alembic_version'"
                )
            )
        ).all()
        await conn.execute(text("TRUNCATE " + ", ".join(names) + " CASCADE"))
    from sqlalchemy.ext.asyncio import AsyncSession

    async with AsyncSession(engine, expire_on_commit=False) as s:
        yield s
    await engine.dispose()
