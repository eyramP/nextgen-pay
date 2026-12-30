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
from backend.app.auth.service import full_names
from backend.app.core.errors import api_error
from backend.app.core.money import percent
from backend.app.merchants import pausing, terms
from backend.app.merchants.models import Merchant, Paused
from backend.app.merchants.service import find_merchants, lock_merchant
from backend.app.merchants.terms import Limits
from backend.app.payouts.checking import CHECKERS, forget_approvals
from backend.app.staff.activity import record, without_private_parts
from backend.app.staff.models import ChangeKind, ChangeStatus, Event, StaffChange
from backend.app.staff.schema import ChangeView, ShopName
from backend.app.staff.service import lock_people, use_code

LASTS = timedelta(days=7)
MOST_WAITING = 100
MOST_OF_MINE = 20

# Who may ask for it, and so also approve it when a colleague asked
ROLES = {
    ChangeKind.CONTINUE: {StaffRole.COMPLIANCE, StaffRole.ADMIN},
    ChangeKind.FEE: {StaffRole.FINANCE, StaffRole.ADMIN},
    ChangeKind.LIMITS: {StaffRole.COMPLIANCE, StaffRole.ADMIN},
}


def _roles(kind: ChangeKind, shop: Merchant) -> set[StaffRole]:
    """Finance may let a shop continue when it was refusing a payout that paused it"""
    if kind == ChangeKind.CONTINUE and shop.pause_by_check:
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


def _check_role(user: User, kind: ChangeKind, shop: Merchant) -> None:
    if user.staff_role not in _roles(kind, shop):
        raise api_error(403, "Your role does not allow this")


def _now(kind: ChangeKind, shop: Merchant) -> dict:
    """What a change of this kind would replace. Compared again before it is made"""
    if kind == ChangeKind.FEE:
        return {"fee_bps": shop.fee_bps}
    if kind == ChangeKind.LIMITS:
        return asdict(Limits.of(shop))
    return {
        "level": shop.paused.value,
        "reason": shop.pause_reason,
        "about_fraud": shop.pause_about_fraud,
        "at": shop.paused_at and shop.paused_at.isoformat(),
    }


def _limits_in_log(old: Limits, new: Limits) -> str:
    return ", ".join(f"{name} {a} to {b}" for name, a, b in new.changes_from(old))


def _in_log(change: StaffChange) -> str:
    if change.kind == ChangeKind.FEE.value:
        old, new = percent(change.old["fee_bps"]), percent(change.new["fee_bps"])
        return f"Fee {old} to {new}"
    if change.kind == ChangeKind.LIMITS.value:
        return _limits_in_log(Limits(**change.old), Limits(**change.new))
    return "Let the shop continue"


def _status(change: StaffChange, asker: User, shop: Merchant) -> ChangeStatus:
    if change.outcome:
        return ChangeStatus(change.outcome)
    kind = ChangeKind(change.kind)
    if (
        utc_now() >= change.created_at + LASTS
        or asker.staff_role not in _roles(kind, shop)
        or change.old != _now(kind, shop)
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
        detail=f"{_limits_in_log(old, new)}. {without_private_parts(reason)}",
    )
    await terms.save_limits(shop, new, session)
    return shop


async def _ask(
    user: User,
    kind: ChangeKind,
    shop: Merchant,
    new: dict,
    reason: str,
    session: AsyncSession,
) -> None:
    """Needs the shop locked, so there is never more than one open request of a kind"""
    rows = await session.exec(
        select(StaffChange, User)
        .join(User, col(User.id) == col(StaffChange.asked_by))
        .where(
            StaffChange.merchant_id == shop.id,
            StaffChange.kind == kind.value,
            col(StaffChange.outcome).is_(None),
        )
    )
    for change, asker in rows.all():
        if _status(change, asker, shop) == ChangeStatus.WAITING:
            raise api_error(
                409, "Someone already asked for this", "It waits for a colleague"
            )
        _close(change, ChangeStatus.ENDED)
    await session.flush()
    change = StaffChange(
        kind=kind.value,
        merchant_id=shop.id,
        old=_now(kind, shop),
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


async def _open_for_answer(
    user: User, session_id: uuid.UUID, change_id: uuid.UUID, session: AsyncSession
) -> tuple[StaffChange, Merchant]:
    """Checks everything again, with all of it locked. Always the shop first, then the
    people, so nobody waits for each other"""
    change = await _find(change_id, session)
    kind = ChangeKind(change.kind)
    shop = await lock_merchant(change.merchant_id, session)
    _check_role(user, kind, shop)
    roles = _roles(kind, shop)
    people = await lock_people(user, session_id, {change.asked_by}, roles, session)
    await session.refresh(change)
    if change.asked_by == user.id:
        raise api_error(
            409,
            "You can't answer this yourself",
            "Wait for a colleague, or take it back",
        )
    if change.outcome:
        raise api_error(409, "This request was already closed", "Reload the page")
    if _status(change, people[change.asked_by], shop) != ChangeStatus.WAITING:
        raise api_error(
            409,
            "This request has ended, or the shop has changed since",
            "Open the shop and ask again if it is still needed",
        )
    return change, shop


async def approve(
    user: User,
    session_id: uuid.UUID,
    change_id: uuid.UUID,
    code: str,
    session: AsyncSession,
) -> None:
    change, shop = await _open_for_answer(user, session_id, change_id, session)
    # Before any change, because a wrong code is saved in the log
    await use_code(user, code, session)
    _close(change, ChangeStatus.APPROVED, user)
    _record(change, Event.CHANGE_APPROVED, user, change.reason, session)
    if change.kind == ChangeKind.FEE.value:
        await terms.save_fee(shop, change.new["fee_bps"], session)
    elif change.kind == ChangeKind.LIMITS.value:
        await terms.save_limits(shop, Limits(**change.new), session)
    else:
        pausing.let_continue(shop)
        await pausing.save_and_tell_owner(shop, session)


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
    shop = await lock_merchant(change.merchant_id, session)
    await session.refresh(change)
    if _status(change, user, shop) != ChangeStatus.WAITING:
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
    shops = {
        shop.id: shop
        for shop in await find_merchants({c.merchant_id for c, _ in rows}, session)
    }
    names = await full_names(
        {change.answered_by for change, _ in rows if change.answered_by}, session
    )
    return [
        ChangeView(
            id=change.id,
            kind=change.kind,
            shop=ShopName.model_validate(
                shops[change.merchant_id], from_attributes=True
            ),
            old=change.old,
            new=change.new,
            reason=change.reason,
            by=f"{asker.first_name} {asker.last_name}",
            at=change.created_at,
            ends_at=change.created_at + LASTS,
            status=_status(change, asker, shops[change.merchant_id]),
            answered_by=names.get(change.answered_by),
            answer=change.answer,
            closed_at=change.closed_at,
        )
        for change, asker in rows
    ]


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
