"""What staff use once they are signed in. Every route names the roles it is for"""

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from backend.app.auth.deps import CurrentSession, DbSession
from backend.app.auth.models import StaffRole, User
from backend.app.auth.schema import Message
from backend.app.merchants.service import get_by_code
from backend.app.payouts.holidays import to_confirm
from backend.app.staff import changes, log, money, papers, people, sessions
from backend.app.staff.deps import require_staff
from backend.app.staff.holidays import KEEPERS
from backend.app.staff.models import Event
from backend.app.staff.payouts import list_to_check
from backend.app.staff.schema import (
    Code,
    LogPage,
    NewColleague,
    NewRole,
    Person,
    Reason,
    TimeLeft,
    ToDo,
)

router = APIRouter(prefix="/staff", tags=["staff"])

all_staff = Depends(require_staff(*StaffRole))
only_admins = Depends(require_staff(StaffRole.ADMIN))
# Which kind of request they may answer is checked with the request
can_answer = Depends(
    require_staff(StaffRole.COMPLIANCE, StaffRole.ADMIN, StaffRole.FINANCE)
)


@router.get("/session", dependencies=[all_staff])
async def get_time_left(signed_in: CurrentSession, session: DbSession) -> TimeLeft:
    """Asking doesn't count as use"""
    return await sessions.get_time_left(signed_in[1], session)


@router.post("/session/used", dependencies=[all_staff])
async def stay_signed_in(signed_in: CurrentSession, session: DbSession) -> TimeLeft:
    """The page sends this when the person does something"""
    return await sessions.stay_signed_in(signed_in[1], session)


@router.get("/to-do")
async def get_to_do(user: Annotated[User, all_staff], session: DbSession) -> ToDo:
    waiting, mine = await changes.for_person(user, session)
    has_money = user.staff_role in money.READERS
    has_holidays = user.staff_role in KEEPERS
    return ToDo(
        businesses=await papers.list_to_check(user, session),
        payouts=await list_to_check(user, session),
        money=await money.problems(session) if has_money else [],
        holidays=await to_confirm(session) if has_holidays else None,
        waiting=waiting,
        mine=mine,
    )


@router.post("/changes/{change_id}/approve", dependencies=[can_answer])
async def approve_change(
    change_id: uuid.UUID, data: Code, signed_in: CurrentSession, session: DbSession
) -> Message:
    await changes.approve(*signed_in, change_id, data.code, session)
    return Message(message="Approved")


@router.post("/changes/{change_id}/refuse", dependencies=[can_answer])
async def refuse_change(
    change_id: uuid.UUID, data: Reason, signed_in: CurrentSession, session: DbSession
) -> Message:
    await changes.refuse(*signed_in, change_id, data.reason, session)
    return Message(message="Refused")


@router.post("/changes/{change_id}/take-back")
async def take_back_change(
    change_id: uuid.UUID, user: Annotated[User, can_answer], session: DbSession
) -> Message:
    await changes.take_back(user, change_id, session)
    return Message(message="Taken back")


@router.get("/people", dependencies=[only_admins])
async def list_people(session: DbSession) -> list[Person]:
    return await people.list_people(session)


@router.post(
    "/people", status_code=status.HTTP_202_ACCEPTED, dependencies=[only_admins]
)
async def ask_for_colleague(
    data: NewColleague, signed_in: CurrentSession, session: DbSession
) -> Message:
    await changes.ask_for_colleague(*signed_in, data, session)
    return Message(message="Another admin has to approve this")


@router.post(
    "/people/{user_id}/role",
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[only_admins],
)
async def ask_for_role(
    user_id: uuid.UUID, data: NewRole, signed_in: CurrentSession, session: DbSession
) -> Message:
    await changes.ask_for_role(*signed_in, user_id, data.role, data.reason, session)
    return Message(message="Another admin has to approve this")


@router.post("/people/{user_id}/remove", dependencies=[only_admins])
async def remove_colleague(
    user_id: uuid.UUID, data: Code, signed_in: CurrentSession, session: DbSession
) -> Message:
    await people.remove_colleague(*signed_in, user_id, data.code, session)
    return Message(message="Removed")


@router.post("/people/{user_id}/authenticator/reset", dependencies=[only_admins])
async def reset_authenticator(
    user_id: uuid.UUID, data: Code, signed_in: CurrentSession, session: DbSession
) -> Message:
    admin, session_id = signed_in
    await people.reset_colleague(admin, session_id, user_id, data.code, session)
    return Message(message="Their authenticator app was reset")


@router.get("/activity", dependencies=[only_admins])
async def get_activity(
    session: DbSession,
    person: uuid.UUID | None = None,
    event: Event | None = None,
    # Its code, as in its payment link
    shop: Annotated[str | None, Query(pattern="^[A-Za-z0-9]{1,20}$")] = None,
    first_day: date | None = None,
    last_day: date | None = None,
    before: Annotated[int | None, Query(ge=1, lt=2**63)] = None,
) -> LogPage:
    merchant = await get_by_code(shop.lower(), session) if shop else None
    if shop and merchant is None:
        return LogPage(lines=[], next=None)
    return await log.get_page(
        session,
        person=person,
        event=event,
        shop=merchant.id if merchant else None,
        first_day=first_day,
        last_day=last_day,
        before=before,
    )
