"""The MCP server. Tools are thin: they validate input and delegate to services."""

from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import httpx
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from jobpilot.config.settings import get_settings
from jobpilot.config.setup import setup_status as _setup_status
from jobpilot.config.user_config import SetupNeeded, require_config
from jobpilot.db.session import make_engine, make_session_factory
from jobpilot.mail.gmail import GmailReader, MailError
from jobpilot.mail.sync import sync_mailbox
from jobpilot.mcp_server import workbench
from jobpilot.mcp_server.health import health as _health
from jobpilot.sources import service as sources
from jobpilot.sources.fetch import make_client

mcp = MCPServer("jobpilot")


def _need_setup():
    """A fresh fork gets a readable "set up first" message, not a database error."""
    try:
        return require_config()
    except SetupNeeded as exc:
        raise ToolError(str(exc)) from None


async def _run(work: Callable[[Any], Awaitable[Any]], write: bool = False) -> Any:
    """Run one tool call in its own session; commit only the tools that change something."""
    _need_setup()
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
async def setup_status() -> dict:
    """What is still to do before JobPilot works: config, database, Gmail, filters, alerts."""
    settings = get_settings()
    db = (await _health(settings))["database"]["status"] == "ok"
    return _setup_status(settings, db)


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


@mcp.tool()
async def sync_mail(days: int | None = None) -> dict:
    """Read new job emails from the user's labelled Gmail (read-only) and ingest them."""
    cfg = get_settings()
    gmail = _need_setup().gmail
    async with httpx.AsyncClient(timeout=30) as http:
        reader = GmailReader(Path(cfg.gmail_token_path), http)
        try:
            report = await _run(
                lambda s: sync_mailbox(
                    s, reader, label=gmail.label, days=days or gmail.lookback_days,
                    limit=gmail.max_messages,
                ),
                write=True,
            )  # fmt: skip
        except MailError as exc:
            return {"ok": False, "error": exc.code, "hint": str(exc)}
    summary = {k: v for k, v in vars(report).items() if isinstance(v, int) and v}
    return {
        "ok": True,
        **summary,
        "not_ingested": report.not_ingested[:10],
        "failed": report.failed[:10],
    }


@mcp.tool()
async def list_sources() -> dict:
    """ATS boards being read, and boards found but on hold (waiting for the user to confirm)."""

    async def work(s):
        return {"active": await sources.list_sources(s), "on_hold": await sources.held_mappings(s)}

    return await _run(work)


@mcp.tool()
async def sync_sources(only: str | None = None) -> list[dict]:
    """Read every active ATS board (public job-board APIs); `only` filters by name."""
    async with make_client() as client:
        lines = await _run(lambda s: sources.sync_all(s, client, only), write=True)
    return [vars(ln) for ln in lines]
