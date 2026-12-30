"""Changes that need a second person: one asks, and a colleague approves or refuses.

A request ends by itself after a week, when the person who asked may no longer ask for
it, or when what it would change has changed. That follows from the records each time,
so nothing has to end it in the background.
"""

import uuid
from collections.abc import Sequence
from datetime import timedelta

from sqlalchemy import ColumnElement, and_, false, not_, true
from sqlmodel import col, select, update
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.app.auth.models import StaffRole, User, utc_now
from backend.app.auth.service import full_names
from backend.app.core.errors import api_error
from backend.app.merchants import pausing
from backend.app.merchants.models import Merchant, Paused
from backend.app.merchants.service import find_merchants, lock_merchant
from backend.app.payouts.checking import CHECKERS, forget_approvals
from backend.app.staff.activity import record, without_private_parts
from backend.app.staff.models import ChangeKind, ChangeStatus, Event, StaffChange
from backend.app.staff.schema import ChangeView, ShopName
from backend.app.staff.service import lock_people, use_code

LASTS = timedelta(days=7)
MOST_WAITING = 100
MOST_OF_MINE = 20

IN_LOG = {ChangeKind.CONTINUE: "Let the shop continue"}


def _roles(kind: ChangeKind, shop: Merchant) -> set[StaffRole]:
    """Who may ask for it, and so also approve it when a colleague asked"""
    by_check = {StaffRole.FINANCE} if shop.pause_by_check else set()
    return {
        ChangeKind.CONTINUE: {StaffRole.COMPLIANCE, StaffRole.ADMIN} | by_check,
    }[kind]


def _may(user: User) -> ColumnElement[bool]:
    """The same for a query: which requests are up to them"""
    if user.staff_role in (StaffRole.COMPLIANCE, StaffRole.ADMIN):
        return true()
    if user.staff_role == StaffRole.FINANCE:
        shops = select(Merchant.id).where(col(Merchant.pause_by_check))
        return and_(
            col(StaffChange.kind) == ChangeKind.CONTINUE.value,
            col(StaffChange.merchant_id).in_(shops),
        )
    return false()


def _check_role(user: User, kind: ChangeKind, shop: Merchant) -> None:
    if user.staff_role not in _roles(kind, shop):
        raise api_error(403, "Your role does not allow this")


def _now(kind: ChangeKind, shop: Merchant) -> dict:
    """What a change of this kind would replace. Compared again before it is made"""
    return {
        ChangeKind.CONTINUE: {
            "level": shop.paused.value,
            "reason": shop.pause_reason,
            "about_fraud": shop.pause_about_fraud,
            "at": shop.paused_at and shop.paused_at.isoformat(),
        }
    }[kind]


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
    what = IN_LOG[ChangeKind(change.kind)]
    record(
        by.id,
        event,
        session,
        merchant_id=change.merchant_id,
        detail=without_private_parts(f"{what}. {reason}" if reason else what),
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


async def waiting_for_shop(shop: Merchant, session: AsyncSession) -> ChangeView | None:
    """The request to let it continue, if one waits"""
    views = await _views(
        [
            StaffChange.merchant_id == shop.id,
            StaffChange.kind == ChangeKind.CONTINUE.value,
            col(StaffChange.outcome).is_(None),
        ],
        1,
        session,
    )
    return next((v for v in views if v.status == ChangeStatus.WAITING), None)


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
