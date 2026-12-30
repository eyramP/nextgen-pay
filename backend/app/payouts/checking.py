"""Large payouts, which wait until our staff have checked them.

Whoever approves or refuses one has the shop locked, so it can't cross with a pause, a
new account or a colleague's answer.
"""

import uuid
from collections import defaultdict
from dataclasses import dataclass, field

from sqlalchemy import func
from sqlmodel import col, delete, select
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.app.auth.models import StaffRole, User, utc_now
from backend.app.core.config import settings
from backend.app.core.errors import api_error
from backend.app.ledger import service as ledger
from backend.app.merchants.models import Merchant, Paused
from backend.app.notifications.service import Event
from backend.app.payments.providers import next_check
from backend.app.payouts import payday
from backend.app.payouts.models import (
    Payout,
    PayoutAccount,
    PayoutApproval,
    PayoutFailure,
    PayoutStatus,
)
from backend.app.payouts.news import email_owner
from backend.app.payouts.service import find_accounts, get_accounts

CHECKERS = {StaffRole.FINANCE, StaffRole.ADMIN}
MOST_WAITING = 50


def checks_needed(payout: Payout, by: User) -> int:
    """When this person approves it. An admin needs nobody else"""
    if by.staff_role == StaffRole.ADMIN:
        return 1
    return 2 if payout.amount > settings.TWO_CHECKS_ABOVE else 1


async def find(payout_id: uuid.UUID, session: AsyncSession) -> Payout:
    payout = await session.get(Payout, payout_id)
    if payout is None:
        raise api_error(404, "Payout not found")
    return payout


async def check_waits(payout: Payout, session: AsyncSession) -> None:
    """Reads it again and locks it. Lock the shop before"""
    await session.refresh(payout, with_for_update=True)
    if payout.status != PayoutStatus.WAITING:
        raise api_error(409, "This payout doesn't wait anymore", "Reload the page")


async def account_to_pay(
    payout: Payout, shop: Merchant, session: AsyncSession
) -> PayoutAccount:
    if shop.paused != Paused.NOTHING:
        raise api_error(
            409, "This shop's payouts are paused", "Approve it once the shop continues"
        )
    account, _ = await get_accounts(payout.merchant_id, session)
    if account is None or account.stopped_at:
        raise api_error(
            409,
            "This shop has no account that works",
            "Approve it once the owner has solved that",
        )
    return account


async def approvals(
    payouts: set[uuid.UUID], session: AsyncSession
) -> list[tuple[PayoutApproval, User]]:
    """Of those who may still do it, oldest first"""
    rows = await session.exec(
        select(PayoutApproval, User)
        .join(User, col(User.id) == col(PayoutApproval.user_id))
        .where(
            col(PayoutApproval.payout_id).in_(payouts),
            col(User.staff_role).in_(CHECKERS),
        )
        .order_by(col(PayoutApproval.created_at))
    )
    return list(rows.all())


async def approve(
    payout: Payout,
    account: PayoutAccount,
    user_id: uuid.UUID,
    is_last: bool,
    session: AsyncSession,
) -> None:
    """Commits. After the last one it is sent at once"""
    now = utc_now()
    # An admin may have done it before, in another role
    await session.merge(
        PayoutApproval(payout_id=payout.id, user_id=user_id, account_id=account.id)
    )
    if is_last:
        payout.status = PayoutStatus.SENDING
        payout.account_id = account.id
        payout.provider = account.provider
        payout.sent_at = now
        payout.next_check_at = next_check(now, now)
    # Before the provider is asked, as for every payout
    await session.commit()
    if is_last:
        await payday.send(payout, account)


async def refuse(payout: Payout, session: AsyncSession) -> None:
    """The money goes back to the balance. Commit it, and then call tell_refused"""
    payout.status = PayoutStatus.FAILED
    payout.failure_reason = PayoutFailure.REFUSED
    payout.completed_at = utc_now()
    await ledger.record(
        f"payout:{payout.id}:{payout.status.value}",
        {
            ledger.IN_TRANSIT: payout.amount,
            ledger.merchant_account(payout.merchant_id): -payout.amount,
        },
        session,
    )
    await payday.record(payout, Event.PAYOUT_REFUSED, session)


async def tell_refused(payout: Payout, why: str | None) -> None:
    """Never raises. Without a reason when the shop may not know it"""
    payday.tell(payout, Event.PAYOUT_REFUSED)
    await email_owner(payout.id, why=why)


async def forget_approvals(user_id: uuid.UUID, session: AsyncSession) -> None:
    """Of someone who may no longer give them. Commit it together with their role"""
    waiting = select(Payout.id).where(Payout.status == PayoutStatus.WAITING)
    await session.exec(
        delete(PayoutApproval).where(
            col(PayoutApproval.user_id) == user_id,
            col(PayoutApproval.payout_id).in_(waiting),
        )
    )


@dataclass
class Usual:
    """The payouts that this shop was paid before"""

    count: int = 0
    average: int = 0
    largest: int = 0


@dataclass
class ToCheck:
    payout: Payout
    # In use now, and when another one takes over
    account: PayoutAccount | None
    change: PayoutAccount | None
    usual: Usual
    approved_by: list[User] = field(default_factory=list)


async def list_waiting(session: AsyncSession) -> list[ToCheck]:
    """Oldest first"""
    payouts = (
        await session.exec(
            select(Payout)
            .where(Payout.status == PayoutStatus.WAITING)
            .order_by(col(Payout.created_at), col(Payout.id))
            .limit(MOST_WAITING)
        )
    ).all()
    if not payouts:
        return []
    shops = {payout.merchant_id for payout in payouts}
    accounts = await find_accounts(shops, session)
    paid = await session.exec(
        select(
            Payout.merchant_id,
            func.count(),
            func.avg(Payout.amount),
            func.max(Payout.amount),
        )
        .where(col(Payout.merchant_id).in_(shops), Payout.status == PayoutStatus.PAID)
        .group_by(col(Payout.merchant_id))
    )
    usual = {
        shop: Usual(count, int(average), largest)
        for shop, count, average, largest in paid
    }
    approved = defaultdict(list)
    for approval, user in await approvals({p.id for p in payouts}, session):
        approved[approval.payout_id, approval.account_id].append(user)
    found = []
    for payout in payouts:
        account, change = accounts[payout.merchant_id]
        found.append(
            ToCheck(
                payout,
                account,
                change,
                usual.get(payout.merchant_id, Usual()),
                approved[payout.id, account.id] if account else [],
            )
        )
    return found
