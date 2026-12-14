from pathlib import Path

from sqlalchemy import func, select

from jobpilot.db.models import Application, ProcessedEmail
from jobpilot.mail.gmail import MailMessage
from jobpilot.mail.sync import sync_mailbox
from jobpilot.tracker.importer import seed_portals

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "emails"


class FakeReader:
    def __init__(self, names):
        self.names, self.queries = names, []

    async def fetch(self, query, limit):
        self.queries.append((query, limit))
        return [MailMessage(n, (FIX / f"{n}.eml").read_bytes(), 0) for n in self.names]


async def test_mailbox_sync_ingests_once_and_uses_the_label_query(session):
    await seed_portals(session)
    await session.commit()
    reader = FakeReader(["linkedin_application_confirmation", "ust_ripplehire_confirmation"])
    first = await sync_mailbox(session, reader, label="jobpilot", days=7, limit=50)
    assert first.ingested == 2 and not first.failed
    assert reader.queries == [("label:jobpilot newer_than:7d", 50)]
    again = await sync_mailbox(session, reader, label="jobpilot", days=7, limit=50)
    assert again.ingested == 0 and again.already_done == 2
    assert await session.scalar(select(func.count()).select_from(ProcessedEmail)) == 2
    assert await session.scalar(select(func.count()).select_from(Application)) >= 2
