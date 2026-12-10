import pytest

from jobpilot import __version__
from jobpilot.config.settings import Settings
from jobpilot.mcp_server.health import health
from jobpilot.mcp_server.server import mcp


async def test_health_reports_version_and_degraded_without_db():
    s = Settings(_env_file=None, database_url="postgresql+asyncpg://u:p@127.0.0.1:1/none")
    out = await health(s)
    assert out["version"] == __version__
    assert out["database"]["status"] == "unreachable"
    assert out["status"] == "degraded"


async def test_health_never_leaks_the_database_url():
    s = Settings(_env_file=None, database_url="postgresql+asyncpg://user:hunter2@127.0.0.1:1/db")
    assert "hunter2" not in str(await health(s))


async def test_mcp_lists_the_health_tool():
    names = [t.name for t in await mcp.list_tools()]
    assert "health" in names


@pytest.mark.parametrize("name", ["health"])
async def test_tool_has_description(name):
    tool = next(t for t in await mcp.list_tools() if t.name == name)
    assert tool.description
