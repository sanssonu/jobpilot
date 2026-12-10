import uuid

import pytest
from sqlalchemy import select

from jobpilot.db.models import ReviewItem
from jobpilot.mcp_server import workbench
from jobpilot.tracker.importer import seed_portals

from .test_ingest import fx, ingest


@pytest.fixture
async def ready(session):
    await seed_portals(session)
    await session.commit()
    return session


async def _open_item(session) -> ReviewItem:
    await ingest(session, fx("deshaw_confirmation"))
    return await session.scalar(select(ReviewItem).where(ReviewItem.kind == "CONFIRM_MATCH"))


async def test_status_and_queue_show_the_waiting_item(ready):
    item = await _open_item(ready)
    status = await workbench.get_status(ready)
    assert status["open_review_items"].get("CONFIRM_MATCH", 0) >= 1
    queue = await workbench.list_review_items(ready, "CONFIRM_MATCH")
    assert str(item.item_id) in [q["item_id"] for q in queue]


async def test_set_role_closes_the_item_and_shows_in_applications(ready):
    item = await _open_item(ready)
    done = await workbench.set_role(ready, str(item.item_id), "Principal, Tech (GAI Tech)")
    assert done["role"] == "Principal, Tech (GAI Tech)" and done["verification"] == "MANUAL"
    assert await workbench.list_review_items(ready, "CONFIRM_MATCH") == []
    apps = await workbench.list_applications(ready)
    assert any(a["role"] == "Principal, Tech (GAI Tech)" for a in apps)


async def test_bad_input_is_rejected_cleanly(ready):
    item = await _open_item(ready)
    with pytest.raises(ValueError):
        await workbench.set_role(ready, str(item.item_id), "   ")
    with pytest.raises(ValueError):
        await workbench.set_role(ready, "not-a-uuid", "x")
    with pytest.raises(ValueError):
        await workbench.attach_job_link(
            ready, str(item.item_id), "https://evil.example/jobs/view/1/"
        )
    with pytest.raises(ValueError):
        await workbench.dismiss_review_item(ready, str(uuid.uuid4()))


async def test_dismiss(ready):
    item = await _open_item(ready)
    assert (await workbench.dismiss_review_item(ready, str(item.item_id), "dup"))["status"] == (
        "DISMISSED"
    )
