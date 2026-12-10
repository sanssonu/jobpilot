"""Show applications and what is waiting for you.

.venv/bin/python scripts/status.py
"""

import asyncio

from sqlalchemy import func, select

from jobpilot.db.models import Application, Company, Job, ReviewItem
from jobpilot.db.session import make_engine, make_session_factory


async def main() -> None:
    engine = make_engine()
    async with make_session_factory(engine)() as s:
        rows = (
            await s.execute(
                select(Company.canonical_name, Application)
                .join(Application, Application.company_id == Company.company_id)
                .where(Application.stage != "Wishlist")
                .order_by(Application.applied_at)
            )
        ).all()
        print(f"APPLICATIONS ({len(rows)})")
        for name, a in rows:
            when = a.applied_at.strftime("%d %b %H:%M UTC") if a.applied_at else "?"
            link = "linked" if a.job_id else "no job linked"
            role = (a.role or "(role unknown)")[:40]
            print(f"  {when:16} {name[:28]:28} {role:40} [{a.verification_level}, {link}]")
        saved = await s.scalar(
            select(func.count())
            .select_from(Application)
            .where(Application.stage == "Wishlist", Application.job_id.is_not(None))
        )
        seen = await s.scalar(select(func.count()).select_from(Job))
        print(f"\nSAVED JOBS (wishlist): {saved}   JOBS SEEN: {seen}")
        items = (
            await s.scalars(
                select(ReviewItem)
                .where(ReviewItem.status == "OPEN")
                .order_by(ReviewItem.created_at)
            )
        ).all()
        print(f"\nWAITING FOR YOU ({len(items)})")
        for i in items:
            who = await s.get(Company, i.company_id) if i.company_id else None
            detail = i.payload.get("reason") or i.payload.get("name") or ""
            print(f"  {i.kind:14} {(who.canonical_name if who else '')[:26]:26} {detail}")
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
