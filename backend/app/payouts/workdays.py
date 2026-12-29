"""Which days payouts go out on"""

from datetime import date, timedelta

from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.app.payouts.models import Holiday

SATURDAY = 5


async def first_workday(day: date, session: AsyncSession) -> date:
    """This day if it is a working day, or else the next one"""
    holidays = set(
        await session.exec(select(Holiday.day).where(col(Holiday.day) >= day))
    )
    while day.weekday() >= SATURDAY or day in holidays:
        day += timedelta(days=1)
    return day


async def knows_holidays_of(year: int, session: AsyncSession) -> bool:
    found = await session.exec(
        select(Holiday.day)
        .where(col(Holiday.day).between(date(year, 1, 1), date(year, 12, 31)))
        .limit(1)
    )
    return found.first() is not None
