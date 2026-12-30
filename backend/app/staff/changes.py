"""Changes that need a second person: one asks, and a colleague approves or refuses.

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
from backend.app.staff.schema import ChangeView, NewColleague, ShopName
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
        utc_now() >= change.created_at + LASTS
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


async def ask_to_continue(
    user: User, shop_id: uuid.UUID, reason: str, session: AsyncSession
) -> Merchant:
    shop = await lock_merchant(shop_id, session)
    _check_role(user, ChangeKind.CONTINUE, shop)
    if shop.paused == Paused.NOTHING:
        raise api_error(409, "This shop isn't paused", "Reload the page to see it")
    await _ask(
        user, ChangeKind.CONTINUE, shop, {"level": Paused.NOTHING}, reason, session
    )
    return shop


async def ask_for_fee(
    user: User, shop_id: uuid.UUID, fee_bps: int, reason: str, session: AsyncSession
) -> Merchant:
    terms.check_fee(fee_bps)
    shop = await lock_merchant(shop_id, session)
    if fee_bps == shop.fee_bps:
        raise api_error(409, "That is the shop's fee already")
    await _ask(user, ChangeKind.FEE, shop, {"fee_bps": fee_bps}, reason, session)
    return shop


async def change_limits(
    user: User,
    shop_id: uuid.UUID,
    new: Limits,
    seen: Limits,
    reason: str,
    session: AsyncSession,
) -> Merchant:
    """At once when neither goes up. Otherwise it asks a colleague"""
    terms.check_limits(new)
    shop = await lock_merchant(shop_id, session)
    old = Limits.of(shop)
    if old != seen:
        raise api_error(
            409,
            "The shop's limits have changed since you opened this page",
            "Reload it, and look at them again",
        )
    if new == old:
        raise api_error(409, "Those are the shop's limits already")
    if new.is_higher_than(old):
        await _ask(user, ChangeKind.LIMITS, shop, asdict(new), reason, session)
        return shop
    record(
        user.id,
        Event.LIMITS_LOWERED,
        session,
        merchant_id=shop.id,
        detail=f"{new.in_log(old)}. {without_private_parts(reason)}",
    )
    await terms.save_limits(shop, new, session)
    return shop


async def ask_for_colleague(
    user: User, session_id: uuid.UUID, new: NewColleague, session: AsyncSession
) -> None:
    await _lock_admin(user, session_id, set(), session)
    await roles.find_free(new.email, session)
    person = new.model_dump(mode="json", exclude={"reason"})
    await _ask(user, ChangeKind.COLLEAGUE, None, person, new.reason, session)


async def ask_for_role(
    user: User,
    session_id: uuid.UUID,
    colleague_id: uuid.UUID,
    role: StaffRole,
    reason: str,
    session: AsyncSession,
) -> None:
    if colleague_id == user.id:
        raise api_error(409, "You can't change your own role", "Ask another admin")
    people = await _lock_admin(user, session_id, {colleague_id}, session)
    colleague = people.get(colleague_id)
    if colleague is None or colleague.staff_role is None:
        raise api_error(404, "Not found")
    if colleague.staff_role == role:
        raise api_error(409, "That is their role already")
    await roles.check_admins_stay(colleague, session)
    await _ask(user, ChangeKind.ROLE, colleague, {"role": role.value}, reason, session)


async def _lock_admin(
    user: User, session_id: uuid.UUID, colleagues: set[uuid.UUID], session: AsyncSession
) -> dict[uuid.UUID, User]:
    await roles.lock_roles(session)
    return await lock_people(user, session_id, colleagues, {StaffRole.ADMIN}, session)


async def _ask(
    user: User,
    kind: ChangeKind,
    about: About,
    new: dict,
    reason: str,
    session: AsyncSession,
) -> None:
    """Needs the shop or the roles locked, so there is never more than one open request
    of a kind"""
    shop_id = about.id if isinstance(about, Merchant) else None
    colleague_id = about.id if isinstance(about, User) else None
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
        if _status(change, asker, about) == ChangeStatus.WAITING:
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
        reason=reason,
        asked_by=user.id,
        created_at=utc_now(),
    )
    session.add(change)
    _record(change, Event.CHANGE_ASKED, user, reason, session)
    await session.commit()


async def _find(change_id: uuid.UUID, session: AsyncSession) -> StaffChange:
    change = await session.get(StaffChange, change_id)
    if change is None:
        raise api_error(404, "Request not found")
    return change


async def _lock_about(change: StaffChange, session: AsyncSession) -> About:
    """A colleague is locked with the other people"""
    if change.merchant_id:
        return await lock_merchant(change.merchant_id, session)
    await roles.lock_roles(session)
    if change.about_user_id is None:
        return None
    return await session.get(User, change.about_user_id, populate_existing=True)


async def _open_for_answer(
    user: User, session_id: uuid.UUID, change_id: uuid.UUID, session: AsyncSession
) -> tuple[StaffChange, About]:
    """Checks everything again, with all of it locked. Always the shop or the roles
    first, then the people, so nobody waits for each other"""
    change = await _find(change_id, session)
    kind = ChangeKind(change.kind)
    about = await _lock_about(change, session)
    _check_role(user, kind, about)
    colleagues = {change.asked_by, change.about_user_id} - {None}
    people = await lock_people(
        user, session_id, colleagues, _roles(kind, about), session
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
    # A right code counts once, so not before it is known that this can be done
    if change.kind == ChangeKind.COLLEAGUE.value:
        await roles.find_free(change.new["email"], session)
    elif change.kind == ChangeKind.ROLE.value:
        await roles.check_admins_stay(about, session)
    # Before any change, because a wrong code is saved in the log
    await use_code(user, code, session)
    if change.kind == ChangeKind.COLLEAGUE.value:
        about = await roles.add_colleague(
            **change.new | {"role": StaffRole(change.new["role"])}, session=session
        )
        change.about_user_id = about.id
    _close(change, ChangeStatus.APPROVED, user)
    _record(change, Event.CHANGE_APPROVED, user, change.reason, session)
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


async def end_those_about(user: User, session: AsyncSession) -> None:
    """Someone who left. Or they would count again if the person comes back"""
    await session.exec(
        update(StaffChange)
        .where(
            col(StaffChange.about_user_id) == user.id,
            col(StaffChange.outcome).is_(None),
        )
        .values(outcome=ChangeStatus.ENDED.value, closed_at=utc_now())
        .execution_options(synchronize_session=False)
    )
