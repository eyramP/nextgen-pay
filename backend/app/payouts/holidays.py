"""Changing the days on which no payouts go out. Nothing here commits, and every change
first locks the list, so two at once can't cross"""

import uuid
from collections.abc import Collection, Sequence
from datetime import date, timedelta

from sqlmodel import col, func, select
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.app.auth.models import utc_now
from backend.app.core.background import Lock
from backend.app.core.errors import api_error
from backend.app.payouts.models import Holiday, HolidayYear

# Further ahead is a typing mistake
YEARS_AHEAD = 2
NOVEMBER = 11


def today() -> date:
    return utc_now().date()


def tomorrow() -> date:
    return today() + timedelta(days=1)


def last_day() -> date:
    return date(today().year + YEARS_AHEAD, 12, 31)


async def _lock(session: AsyncSession) -> None:
    await session.exec(select(func.pg_advisory_xact_lock(Lock.HOLIDAYS.value)))


async def _lock_for(day: date, session: AsyncSession) -> Holiday | None:
    """Payouts of today may be on their way, so today stays as it is"""
    await _lock(session)
    if day <= today():
        raise api_error(409, "Only days from tomorrow on can change")
    if day > last_day():
        raise api_error(409, f"This day is after {last_day().year}")
    return await session.get(Holiday, day, populate_existing=True)


async def _existing(day: date, session: AsyncSession) -> Holiday:
    holiday = await _lock_for(day, session)
    if holiday is None:
        raise api_error(404, "This day is not in the list", "Reload the page")
    return holiday


async def add(day: date, name: str, session: AsyncSession) -> None:
    if holiday := await _lock_for(day, session):
        raise api_error(409, f"This day is in the list already, as {holiday.name}")
    session.add(Holiday(day=day, name=name))


async def rename(day: date, name: str, session: AsyncSession) -> str:
    """Returns the old name"""
    holiday = await _existing(day, session)
    old, holiday.name = holiday.name, name
    return old


async def remove(day: date, session: AsyncSession) -> str:
    """Returns its name"""
    holiday = await _existing(day, session)
    await session.delete(holiday)
    return holiday.name


async def of_year(year: int, session: AsyncSession) -> Sequence[Holiday]:
    found = await session.exec(
        select(Holiday)
        .where(col(Holiday.day).between(date(year, 1, 1), date(year, 12, 31)))
        .order_by(col(Holiday.day))
    )
    return found.all()


async def years(session: AsyncSession) -> list[int]:
    """Those with holidays, and those that can get them"""
    year = func.extract("year", col(Holiday.day))
    known = {int(year) for year in await session.exec(select(year).distinct())}
    return sorted(known | set(range(today().year, last_day().year + 1)))


async def confirmation(year: int, session: AsyncSession) -> HolidayYear | None:
    return await session.get(HolidayYear, year)


async def confirm(
    year: int, seen: Collection[date], user_id: uuid.UUID, session: AsyncSession
) -> None:
    """Seen are the days this person compared"""
    await _lock(session)
    if not today().year <= year <= last_day().year:
        raise api_error(409, "Only this year and the next ones can be confirmed")
    if await confirmation(year, session):
        raise api_error(409, "This year was already confirmed", "Reload the page")
    days = {holiday.day for holiday in await of_year(year, session)}
    if days != set(seen):
        raise api_error(
            409,
            "The list has changed since you opened this page",
            "Reload it, and look at it again",
        )
    if not days:
        raise api_error(409, "This year has no holidays yet", "Add them first")
    session.add(HolidayYear(year=year, confirmed_at=utc_now(), confirmed_by=user_id))


async def to_confirm(session: AsyncSession) -> int | None:
    """The next year from November on, and it stays that one until it is confirmed"""
    now = today()
    year = now.year + (now.month >= NOVEMBER)
    return None if await confirmation(year, session) else year
