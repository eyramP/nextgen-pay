"""Changes that need a second person: one asks, and a colleague approves or refuses.
An admin needs nobody, only a new code, and makes them at once.

A request ends by itself after a week, when the person who asked may no longer ask for
it, or when what it would change has changed. That follows from the records each time,
so nothing has to end it in the background.
"""

import uuid
from collections.abc import Sequence
from dataclasses import asdict
from datetime import timedelta

from sqlalchemy import ColumnElement, and_, not_, or_
from sqlmodel import col, select, update
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.app.auth.models import StaffRole, User, utc_now
from backend.app.auth.service import email_welcome_link
from backend.app.core.errors import api_error
from backend.app.core.money import percent
from backend.app.merchants import pausing, terms
from backend.app.merchants.models import Merchant, Paused
from backend.app.merchants.service import find_merchants, lock_merchant
from backend.app.merchants.terms import Limits
from backend.app.payouts.checking import CHECKERS, forget_approvals
from backend.app.staff import roles
from backend.app.staff.activity import record, without_private_parts
from backend.app.staff.models import ChangeKind, ChangeStatus, Event, StaffChange
from backend.app.staff.schema import (
    AskOrDo,
    ChangeView,
    NewColleague,
    NewFee,
    NewLimits,
    NewRole,
    ShopName,
)
from backend.app.staff.service import lock_people, use_code

LASTS = timedelta(days=7)
MOST_WAITING = 100
MOST_OF_MINE = 20

# Who may ask for it, and so also approve it when a colleague asked
ROLES = {
    ChangeKind.CONTINUE: {StaffRole.COMPLIANCE, StaffRole.ADMIN},
    ChangeKind.FEE: {StaffRole.FINANCE, StaffRole.ADMIN},
    ChangeKind.LIMITS: {StaffRole.COMPLIANCE, StaffRole.ADMIN},
    ChangeKind.COLLEAGUE: {StaffRole.ADMIN},
    ChangeKind.ROLE: {StaffRole.ADMIN},
}

# Only admins make these, so nobody asks for them. Requests from when they did have ended
_NEVER_ASKED = {ChangeKind.COLLEAGUE, ChangeKind.ROLE}

# What a request is about: a shop, a colleague, or nobody yet who works here
About = Merchant | User | None


def _roles(kind: ChangeKind, about: About) -> set[StaffRole]:
    """Finance may let a shop continue when it was refusing a payout that paused it"""
    if kind == ChangeKind.CONTINUE and about.pause_by_check:
        return ROLES[kind] | {StaffRole.FINANCE}
    return ROLES[kind]


def _may(user: User) -> ColumnElement[bool]:
    """The same for a query: which requests are up to them"""
    kind = col(StaffChange.kind)
    theirs = kind.in_(
        [k.value for k, roles in ROLES.items() if user.staff_role in roles]
    )
    if user.staff_role != StaffRole.FINANCE:
        return theirs
    shops = select(Merchant.id).where(col(Merchant.pause_by_check))
    return or_(
        theirs,
        and_(
            kind == ChangeKind.CONTINUE.value, col(StaffChange.merchant_id).in_(shops)
        ),
    )


def _check_role(user: User, kind: ChangeKind, about: About) -> None:
    if user.staff_role not in _roles(kind, about):
        raise api_error(403, "Your role does not allow this")


def _now(kind: ChangeKind, about: About) -> dict:
    """What a change of this kind would replace. Compared again before it is made"""
    if kind == ChangeKind.COLLEAGUE:
        return {}
    if kind == ChangeKind.ROLE:
        return {"role": about.staff_role and about.staff_role.value}
    if kind == ChangeKind.FEE:
        return {"fee_bps": about.fee_bps}
    if kind == ChangeKind.LIMITS:
        return asdict(Limits.of(about))
    return {
        "level": about.paused.value,
        "reason": about.pause_reason,
        "about_fraud": about.pause_about_fraud,
        "at": about.paused_at and about.paused_at.isoformat(),
    }


def _in_log(change: StaffChange) -> str:
    if change.kind == ChangeKind.FEE.value:
        old, new = percent(change.old["fee_bps"]), percent(change.new["fee_bps"])
        return f"Fee {old} to {new}"
    if change.kind == ChangeKind.LIMITS.value:
        return Limits(**change.new).in_log(Limits(**change.old))
    if change.kind == ChangeKind.COLLEAGUE.value:
        new = change.new
        email = without_private_parts(new["email"])
        return f"{_name(new)}, {email}, as {new['role']}"
    if change.kind == ChangeKind.ROLE.value:
        return f"Role {change.old['role']} to {change.new['role']}"
    return "Let the shop continue"


def _name(person: dict) -> str:
    return f"{person['first_name']} {person['last_name']}"


def _status(change: StaffChange, asker: User, about: About) -> ChangeStatus:
    if change.outcome:
        return ChangeStatus(change.outcome)
    kind = ChangeKind(change.kind)
    if (
        kind in _NEVER_ASKED
        or utc_now() >= change.created_at + LASTS
        or asker.staff_role not in _roles(kind, about)
        or change.old != _now(kind, about)
    ):
        return ChangeStatus.ENDED
    return ChangeStatus.WAITING


def _close(change: StaffChange, outcome: ChangeStatus, by: User | None = None) -> None:
    change.outcome = outcome.value
    change.closed_at = utc_now()
    change.answered_by = by.id if by else None


def _record(change: StaffChange, event: Event, by: User, reason: str, session) -> None:
    what = _in_log(change)
    # Hidden only in the reason, because a large amount looks like an account number
    hidden = without_private_parts(reason)
    record(
        by.id,
        event,
        session,
        merchant_id=change.merchant_id,
        about_user_id=change.about_user_id,
        detail=f"{what}. {hidden}" if hidden else what,
    )


async def let_continue(
    user: User,
    session_id: uuid.UUID,
    shop_id: uuid.UUID,
    data: AskOrDo,
    session: AsyncSession,
) -> Merchant:
    shop = await _lock_shop(user, session_id, shop_id, session)
    _check_role(user, ChangeKind.CONTINUE, shop)
    if shop.paused == Paused.NOTHING:
        raise api_error(409, "This shop isn't paused", "Reload the page to see it")
    new = {"level": Paused.NOTHING}
    await _ask_or_do(user, ChangeKind.CONTINUE, shop, new, data, session)
    return shop


async def change_fee(
    user: User,
    session_id: uuid.UUID,
    shop_id: uuid.UUID,
    data: NewFee,
    session: AsyncSession,
) -> Merchant:
    terms.check_fee(data.fee_bps)
    shop = await _lock_shop(user, session_id, shop_id, session)
    _check_role(user, ChangeKind.FEE, shop)
    if data.fee_bps == shop.fee_bps:
        raise api_error(409, "That is the shop's fee already")
    new = {"fee_bps": data.fee_bps}
    await _ask_or_do(user, ChangeKind.FEE, shop, new, data, session)
    return shop


async def change_limits(
    user: User,
    session_id: uuid.UUID,
    shop_id: uuid.UUID,
    data: NewLimits,
    session: AsyncSession,
) -> Merchant:
    """At once when neither goes up. Otherwise it is like the other changes"""
    new = Limits(data.payment_limit, data.daily_limit)
    terms.check_limits(new)
    shop = await _lock_shop(user, session_id, shop_id, session)
    _check_role(user, ChangeKind.LIMITS, shop)
    old = Limits.of(shop)
    if old != Limits(data.seen.payment_limit, data.seen.daily_limit):
        raise api_error(
            409,
            "The shop's limits have changed since you opened this page",
            "Reload it, and look at them again",
        )
    if new == old:
        raise api_error(409, "Those are the shop's limits already")
    if new.is_higher_than(old):
        await _ask_or_do(user, ChangeKind.LIMITS, shop, asdict(new), data, session)
        return shop
    record(
        user.id,
        Event.LIMITS_LOWERED,
        session,
        merchant_id=shop.id,
        detail=f"{new.in_log(old)}. {without_private_parts(data.reason)}",
    )
    await terms.save_limits(shop, new, session)
    return shop


async def add_colleague(
    user: User, session_id: uuid.UUID, new: NewColleague, session: AsyncSession
) -> None:
    await _lock_admin(user, session_id, set(), session)
    await roles.find_free(new.email, session)
    person = new.model_dump(mode="json", exclude=set(AskOrDo.model_fields))
    await _ask_or_do(user, ChangeKind.COLLEAGUE, None, person, new, session)


async def change_role(
    user: User,
    session_id: uuid.UUID,
    colleague_id: uuid.UUID,
    data: NewRole,
    session: AsyncSession,
) -> None:
    if colleague_id == user.id:
        raise api_error(409, "You can't change your own role", "Ask another admin")
    people = await _lock_admin(user, session_id, {colleague_id}, session)
    colleague = people.get(colleague_id)
    if colleague is None or colleague.staff_role is None:
        raise api_error(404, "Not found")
    if colleague.staff_role == data.role:
        raise api_error(409, "That is their role already")
    await roles.check_admins_stay(colleague, session)
    new = {"role": data.role.value}
    await _ask_or_do(user, ChangeKind.ROLE, colleague, new, data, session)


async def _lock_shop(
    user: User, session_id: uuid.UUID, shop_id: uuid.UUID, session: AsyncSession
) -> Merchant:
    """And who changes it, so their role and their codes can't change meanwhile"""
    shop = await lock_merchant(shop_id, session)
    await lock_people(user, session_id, set(), set(StaffRole), session)
    return shop


async def _lock_admin(
    user: User, session_id: uuid.UUID, colleagues: set[uuid.UUID], session: AsyncSession
) -> dict[uuid.UUID, User]:
    await roles.lock_roles(session)
    return await lock_people(user, session_id, colleagues, {StaffRole.ADMIN}, session)


async def _ask_or_do(
    user: User,
    kind: ChangeKind,
    about: About,
    new: dict,
    data: AskOrDo,
    session: AsyncSession,
) -> None:
    """Commits. Needs the shop or the roles locked, so there is never more than one open
    request of a kind, and the user"""
    shop_id = about.id if isinstance(about, Merchant) else None
    colleague_id = about.id if isinstance(about, User) else None
    is_admin = user.staff_role == StaffRole.ADMIN
    if is_admin:
        if data.code is None:
            raise api_error(
                400,
                "This needs a new code from your app",
                "Reload the page to enter it",
            )
        # Before any change, because a wrong code is saved in the log
        await use_code(user, data.code, session)
    same = select(StaffChange, User).join(
        User, col(User.id) == col(StaffChange.asked_by)
    )
    same = same.where(
        StaffChange.merchant_id == shop_id,
        StaffChange.about_user_id == colleague_id,
        StaffChange.kind == kind.value,
        col(StaffChange.outcome).is_(None),
    )
    if kind == ChangeKind.COLLEAGUE:
        same = same.where(col(StaffChange.new)["email"].astext == new["email"])
    for change, asker in (await session.exec(same)).all():
        if not is_admin and _status(change, asker, about) == ChangeStatus.WAITING:
            raise api_error(
                409, "Someone already asked for this", "It waits for a colleague"
            )
        _close(change, ChangeStatus.ENDED)
    await session.flush()
    change = StaffChange(
        kind=kind.value,
        merchant_id=shop_id,
        about_user_id=colleague_id,
        old=_now(kind, about),
        new=new,
        reason=data.reason,
        asked_by=user.id,
        created_at=utc_now(),
    )
    if is_admin:
        # Only in the log, because nobody asked for anything
        await _make(change, about, Event.CHANGE_MADE, user, session)
        return
    session.add(change)
    _record(change, Event.CHANGE_ASKED, user, data.reason, session)
    await session.commit()


async def _find(change_id: uuid.UUID, session: AsyncSession) -> StaffChange:
    change = await session.get(StaffChange, change_id)
    if change is None:
        raise api_error(404, "Request not found")
    return change


async def _lock_about(change: StaffChange, session: AsyncSession) -> About:
    if change.merchant_id is None:
        return None
    return await lock_merchant(change.merchant_id, session)


async def _open_for_answer(
    user: User, session_id: uuid.UUID, change_id: uuid.UUID, session: AsyncSession
) -> tuple[StaffChange, About]:
    """Checks everything again, with all of it locked. Always the shop first, then the
    people, so nobody waits for each other"""
    change = await _find(change_id, session)
    kind = ChangeKind(change.kind)
    about = await _lock_about(change, session)
    _check_role(user, kind, about)
    people = await lock_people(
        user, session_id, {change.asked_by}, _roles(kind, about), session
    )
    await session.refresh(change)
    if change.asked_by == user.id:
        raise api_error(
            409,
            "You can't answer this yourself",
            "Wait for a colleague, or take it back",
        )
    if change.outcome:
        raise api_error(409, "This request was already closed", "Reload the page")
    if _status(change, people[change.asked_by], about) != ChangeStatus.WAITING:
        raise api_error(
            409,
            "This request has ended, or what it is about has changed since",
            "Ask again if it is still needed",
        )
    return change, about


async def approve(
    user: User,
    session_id: uuid.UUID,
    change_id: uuid.UUID,
    code: str,
    session: AsyncSession,
) -> None:
    change, about = await _open_for_answer(user, session_id, change_id, session)
    # Before any change, because a wrong code is saved in the log
    await use_code(user, code, session)
    _close(change, ChangeStatus.APPROVED, user)
    await _make(change, about, Event.CHANGE_APPROVED, user, session)


async def _make(
    change: StaffChange, about: About, event: Event, by: User, session: AsyncSession
) -> None:
    """Commits"""
    if change.kind == ChangeKind.COLLEAGUE.value:
        about = await roles.add_colleague(
            **change.new | {"role": StaffRole(change.new["role"])}, session=session
        )
        change.about_user_id = about.id
    _record(change, event, by, change.reason, session)
    if change.kind == ChangeKind.COLLEAGUE.value:
        await session.commit()
        email_welcome_link(about)
    elif change.kind == ChangeKind.ROLE.value:
        about.staff_role = StaffRole(change.new["role"])
        await end_those_of(about, session)
        await session.commit()
    elif change.kind == ChangeKind.FEE.value:
        await terms.save_fee(about, change.new["fee_bps"], session)
    elif change.kind == ChangeKind.LIMITS.value:
        await terms.save_limits(about, Limits(**change.new), session)
    else:
        pausing.let_continue(about)
        await pausing.save_and_tell_owner(about, session)


async def refuse(
    user: User,
    session_id: uuid.UUID,
    change_id: uuid.UUID,
    reason: str,
    session: AsyncSession,
) -> None:
    change, _ = await _open_for_answer(user, session_id, change_id, session)
    _close(change, ChangeStatus.REFUSED, user)
    change.answer = reason
    _record(change, Event.CHANGE_REFUSED, user, reason, session)
    await session.commit()


async def take_back(user: User, change_id: uuid.UUID, session: AsyncSession) -> None:
    change = await _find(change_id, session)
    if change.asked_by != user.id:
        raise api_error(404, "Request not found")
    about = await _lock_about(change, session)
    await session.refresh(change)
    if _status(change, user, about) != ChangeStatus.WAITING:
        raise api_error(409, "This request was already closed", "Reload the page")
    _close(change, ChangeStatus.TAKEN_BACK)
    _record(change, Event.CHANGE_TAKEN_BACK, user, "", session)
    await session.commit()


async def waiting_for_shop(
    shop: Merchant, session: AsyncSession
) -> dict[ChangeKind, ChangeView]:
    """What waits for a colleague. Never more than one of a kind"""
    views = await _views(
        [
            StaffChange.merchant_id == shop.id,
            col(StaffChange.outcome).is_(None),
        ],
        len(ChangeKind),
        session,
    )
    return {view.kind: view for view in views if view.status == ChangeStatus.WAITING}


async def for_person(
    user: User, session: AsyncSession
) -> tuple[list[ChangeView], list[ChangeView]]:
    """What they may answer, oldest first, and what they asked for themselves"""
    waiting = await _views(
        [
            col(StaffChange.outcome).is_(None),
            StaffChange.created_at > utc_now() - LASTS,
            _may(user),
            StaffChange.asked_by != user.id,
        ],
        MOST_WAITING,
        session,
    )
    mine = await _views(
        [StaffChange.asked_by == user.id], MOST_OF_MINE, session, newest_first=True
    )
    return [view for view in waiting if view.status == ChangeStatus.WAITING], mine


async def _views(
    where: Sequence, limit: int, session: AsyncSession, newest_first: bool = False
) -> list[ChangeView]:
    order = (col(StaffChange.created_at), col(StaffChange.id))
    rows = (
        await session.exec(
            select(StaffChange, User)
            .join(User, col(User.id) == col(StaffChange.asked_by))
            .where(*where)
            .order_by(*(o.desc() for o in order) if newest_first else order)
            .limit(limit)
        )
    ).all()
    shops = await find_merchants(
        {change.merchant_id for change, _ in rows if change.merchant_id}, session
    )
    # Those who answered and those it is about
    ids = {id for c, _ in rows for id in (c.answered_by, c.about_user_id) if id}
    people = (await session.exec(select(User).where(col(User.id).in_(ids)))).all()
    known = {found.id: found for found in (*shops, *people)}
    return [
        _view(
            change,
            asker,
            known.get(change.merchant_id or change.about_user_id),
            known.get(change.answered_by),
        )
        for change, asker in rows
    ]


def _view(
    change: StaffChange, asker: User, about: About, answered_by: User | None
) -> ChangeView:
    is_shop = isinstance(about, Merchant)
    return ChangeView(
        id=change.id,
        kind=change.kind,
        shop=ShopName.model_validate(about, from_attributes=True) if is_shop else None,
        colleague=_colleague(change, about),
        old=change.old,
        new=change.new,
        reason=change.reason,
        by=asker.full_name,
        at=change.created_at,
        ends_at=change.created_at + LASTS,
        status=_status(change, asker, about),
        answered_by=answered_by and answered_by.full_name,
        answer=change.answer,
        closed_at=change.closed_at,
    )


def _colleague(change: StaffChange, about: About) -> str | None:
    if change.kind == ChangeKind.COLLEAGUE.value:
        return _name(change.new)
    return about.full_name if isinstance(about, User) else None


async def end_those_of(user: User, session: AsyncSession) -> None:
    """And their approvals, after a new role, or none. Or they would come back with the
    old one. Commit it together with the role"""
    if user.staff_role not in CHECKERS:
        await forget_approvals(user.id, session)
    await session.exec(
        update(StaffChange)
        .where(
            col(StaffChange.asked_by) == user.id,
            col(StaffChange.outcome).is_(None),
            not_(_may(user)),
        )
        .values(outcome=ChangeStatus.ENDED.value, closed_at=utc_now())
        .execution_options(synchronize_session=False)
    )
