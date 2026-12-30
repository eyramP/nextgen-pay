"""The days without payouts, which finance and admins keep. One person is enough"""

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.app.auth.deps import DbSession
from backend.app.auth.models import StaffRole, User
from backend.app.auth.schema import Message
from backend.app.auth.service import full_names
from backend.app.payouts import holidays
from backend.app.staff.activity import record
from backend.app.staff.deps import require_staff
from backend.app.staff.models import Event
from backend.app.staff.schema import (
    HolidayName,
    HolidayView,
    NewHoliday,
    SeenHolidays,
    YearOfHolidays,
)

router = APIRouter(prefix="/staff/holidays", tags=["staff"])

KEEPERS = (StaffRole.FINANCE, StaffRole.ADMIN)
Keeper = Annotated[User, Depends(require_staff(*KEEPERS))]


@router.get("")
async def get_year(
    _: Keeper,
    session: DbSession,
    year: Annotated[int | None, Query(ge=2000, le=9999)] = None,
) -> YearOfHolidays:
    """Without a year it is the one to confirm, or else this one"""
    today = holidays.today()
    if year is None:
        year = await holidays.to_confirm(session) or today.year
    confirmed = await holidays.confirmation(year, session)
    names = await full_names({confirmed.confirmed_by} if confirmed else set(), session)
    return YearOfHolidays(
        year=year,
        years=await holidays.years(session),
        days=[
            HolidayView(day=h.day, name=h.name, can_change=h.day > today)
            for h in await holidays.of_year(year, session)
        ],
        confirmed_at=confirmed and confirmed.confirmed_at,
        confirmed_by=confirmed and names.get(confirmed.confirmed_by),
        first_change=holidays.tomorrow(),
        last_change=holidays.last_day(),
    )


@router.post("", status_code=status.HTTP_201_CREATED)
async def add_holiday(data: NewHoliday, user: Keeper, session: DbSession) -> Message:
    await add(user.id, data.day, data.name, session)
    return Message(message="Added")


@router.post("/{day}/rename")
async def rename_holiday(
    day: date, data: HolidayName, user: Keeper, session: DbSession
) -> Message:
    await rename(user.id, day, data.name, session)
    return Message(message="Renamed")


@router.post("/{day}/remove")
async def remove_holiday(day: date, user: Keeper, session: DbSession) -> Message:
    await remove(user.id, day, session)
    return Message(message="Removed")


@router.post("/years/{year}/confirm")
async def confirm_year(
    year: int, data: SeenHolidays, user: Keeper, session: DbSession
) -> Message:
    await holidays.confirm(year, data.days, user.id, session)
    record(user.id, Event.HOLIDAYS_CONFIRMED, session, detail=str(year))
    await session.commit()
    return Message(message="Confirmed")


# Also for the command on the server, which has no user


def _in_log(day: date, name: str) -> str:
    return f"{day.day} {day:%b %Y}, {name}"


async def add(
    user_id: uuid.UUID | None, day: date, name: str, session: AsyncSession
) -> None:
    await holidays.add(day, name, session)
    record(user_id, Event.HOLIDAY_ADDED, session, detail=_in_log(day, name))
    await session.commit()


async def rename(
    user_id: uuid.UUID | None, day: date, name: str, session: AsyncSession
) -> None:
    old = await holidays.rename(day, name, session)
    detail = f"{_in_log(day, old)} to {name}"
    record(user_id, Event.HOLIDAY_RENAMED, session, detail=detail)
    await session.commit()


async def remove(user_id: uuid.UUID | None, day: date, session: AsyncSession) -> None:
    name = await holidays.remove(day, session)
    record(user_id, Event.HOLIDAY_REMOVED, session, detail=_in_log(day, name))
    await session.commit()
