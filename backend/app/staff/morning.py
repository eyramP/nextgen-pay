"""One email on a working morning, with only how many things wait for someone"""

from sqlmodel import col, select

from backend.app.auth.models import AccountStatus, User, utc_now
from backend.app.core.background import Lock, only_one
from backend.app.core.config import settings
from backend.app.core.db import async_session
from backend.app.core.emails import messages
from backend.app.core.logging import get_logger
from backend.app.payouts.workdays import first_workday
from backend.app.staff import to_do
from backend.app.staff.models import MorningEmail

logger = get_logger()


async def email_if_due() -> int:
    """Once each working day, also after a late start. Returns how many it sent."""
    now = utc_now()
    today = now.date()
    if now.hour < settings.STAFF_EMAIL_HOUR:
        return 0
    counts: list[tuple[User, int]] = []
    async with only_one(Lock.EMAIL_STAFF) as free, async_session() as session:
        if not free or await session.get(MorningEmail, today):
            return 0
        if await first_workday(today, session) != today:
            return 0
        staff = await session.exec(
            select(User).where(
                col(User.staff_role).is_not(None), User.status == AccountStatus.ACTIVE
            )
        )
        for user in staff.all():
            # Also forgets what is gone, for someone who has no page open
            counts.append((user, len((await to_do.bell(user, session)).news)))
        # Saved before anything is sent, so nobody ever gets two
        session.add(MorningEmail(day=today))
        await session.commit()
    sent = 0
    for user, count in counts:
        if not count:
            continue
        try:
            messages.send_to_do_email(user.email, count)
            sent += 1
        except Exception as e:
            # Only the kind of error, because the rest can hold their email
            logger.error(f"No morning email to {user.id}: {type(e).__name__}")
    return sent
