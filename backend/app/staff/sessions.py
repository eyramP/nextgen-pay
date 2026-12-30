"""How long our staff stay signed in. The server decides, not the page"""

import uuid
from datetime import datetime, timedelta

from sqlmodel.ext.asyncio.session import AsyncSession

from backend.app.auth.models import UserSession, utc_now
from backend.app.core.config import settings
from backend.app.staff.schema import TimeLeft


def _unused_until(used_at: datetime) -> datetime:
    return used_at + timedelta(minutes=settings.STAFF_IDLE_MINUTES)


def is_open(user_session: UserSession) -> bool:
    """One without a last use is from before they worked for us, so never counts"""
    used_at = user_session.used_at
    return used_at is not None and _unused_until(used_at) > utc_now()


def _time_left(user_session: UserSession) -> TimeLeft:
    unused_until = _unused_until(user_session.used_at)
    ends_at = min(unused_until, user_session.expires_at)
    return TimeLeft(
        seconds_left=max(0, int((ends_at - utc_now()).total_seconds())),
        can_stay=unused_until < user_session.expires_at,
    )


async def get_time_left(session_id: uuid.UUID, session: AsyncSession) -> TimeLeft:
    return _time_left(await session.get_one(UserSession, session_id))


async def stay_signed_in(session_id: uuid.UUID, session: AsyncSession) -> TimeLeft:
    user_session = await session.get_one(UserSession, session_id)
    user_session.used_at = utc_now()
    await session.commit()
    return _time_left(user_session)
