"""The MCP server. Tools are thin: they validate input and delegate to services."""

from collections.abc import Awaitable, Callable
from typing import Any

from mcp.server.mcpserver import MCPServer

from jobpilot.config.settings import get_settings
from jobpilot.db.session import make_engine, make_session_factory
from jobpilot.mcp_server import workbench
from jobpilot.mcp_server.health import health as _health

mcp = MCPServer("jobpilot")


async def _run(work: Callable[[Any], Awaitable[Any]], write: bool = False) -> Any:
    """Run one tool call in its own session; commit only the tools that change something."""
    engine = make_engine()
    try:
        async with make_session_factory(engine)() as session:
            result = await work(session)
            if write:
                await session.commit()
            return result
    finally:
        await engine.dispose()


@mcp.tool()
async def health() -> dict:
    """Return the JobPilot version and whether the database is reachable."""
    return await _health(get_settings())


@mcp.tool()
async def get_status() -> dict:
    """Counts of applications by stage, jobs seen, and open review items by kind."""
    return await _run(workbench.get_status)


@mcp.tool()
async def list_applications(stage: str | None = None, limit: int = 50) -> list[dict]:
    """Applications, newest first. Pass a stage (e.g. "Applied", "Wishlist") to filter."""
    return await _run(lambda s: workbench.list_applications(s, stage, limit))


@mcp.tool()
async def list_review_items(kind: str | None = None) -> list[dict]:
    """Things waiting for the user: CONFIRM_MATCH (which job was this?) and NEW_COMPANY."""
    return await _run(lambda s: workbench.list_review_items(s, kind))


@mcp.tool()
async def confirm_match(item_id: str, job_id: str) -> dict:
    """The user says a confirmation email is for this job (one of the item's candidates)."""
    return await _run(lambda s: workbench.confirm_match(s, item_id, job_id), write=True)


@mcp.tool()
async def set_role(item_id: str, role: str) -> dict:
    """The user names the role for a confirmation that did not say, and closes the item."""
    return await _run(lambda s: workbench.set_role(s, item_id, role), write=True)


@mcp.tool()
async def attach_job_link(item_id: str, url: str) -> dict:
    """The user gives the LinkedIn job link. Only the link is stored; the page is never opened."""
    return await _run(lambda s: workbench.attach_job_link(s, item_id, url), write=True)


@mcp.tool()
async def dismiss_review_item(item_id: str, reason: str = "") -> dict:
    """The user dismisses a review item that needs no action."""
    return await _run(lambda s: workbench.dismiss_review_item(s, item_id, reason), write=True)
