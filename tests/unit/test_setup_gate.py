import pytest
from mcp.server.mcpserver.exceptions import ToolError

from jobpilot.config.settings import get_settings
from jobpilot.mcp_server import server


@pytest.fixture
def no_config(tmp_path, monkeypatch):
    monkeypatch.setenv("CONFIG_PATH", str(tmp_path / "missing.yaml"))
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


async def test_tools_tell_a_new_user_to_set_up_first(no_config):
    with pytest.raises(ToolError, match="not set up yet"):
        await server.list_applications()
    with pytest.raises(ToolError, match="setup_status"):
        await server.sync_mail()


async def test_health_and_setup_status_work_without_a_config(no_config):
    assert (await server.health())["service"] == "jobpilot"
    result = await server.setup_status()
    assert result["ready"] is False and result["blocking"][0] == "config_file"
