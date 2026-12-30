"""Apart from the rest of the papers, because the background tasks load this first, and
that would make the imports go in a circle"""

from datetime import timedelta

from sqlmodel import col, delete, select

from backend.app.auth.models import utc_now
from backend.app.core.config import settings
from backend.app.core.db import async_session
from backend.app.merchants.models import Papers, PapersFile, PapersStatus


async def forget_refused_files() -> None:
    """The decision, its reason and the numbers stay"""
    oldest = utc_now() - timedelta(days=settings.KEEP_REFUSED_FILES_DAYS)
    refused = select(Papers.id).where(
        Papers.status == PapersStatus.REFUSED, col(Papers.decided_at) < oldest
    )
    async with async_session() as session:
        await session.exec(
            delete(PapersFile).where(col(PapersFile.papers_id).in_(refused))
        )
        await session.commit()
