"""Checking large payouts before they are sent"""

import uuid

from fastapi import APIRouter, Depends
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.app.auth.deps import CurrentSession, DbSession
from backend.app.auth.models import User
from backend.app.auth.schema import Message
from backend.app.core.errors import api_error
from backend.app.core.money import cedis
from backend.app.merchants import pausing
from backend.app.merchants.models import Merchant, Paused
from backend.app.merchants.service import find_merchants, lock_merchant
from backend.app.payouts import checking
from backend.app.payouts.models import Payout
from backend.app.payouts.schema import PayoutAccountView
from backend.app.payouts.simulator import SIMULATOR
from backend.app.staff.activity import record, without_private_parts
from backend.app.staff.deps import require_staff
from backend.app.staff.models import Event
from backend.app.staff.schema import (
    AccountToPay,
    PayoutApprove,
    PayoutToCheck,
    ShopName,
    WhyStopped,
)
from backend.app.staff.service import lock_people, use_code

router = APIRouter(
    prefix="/staff/payouts",
    tags=["staff"],
    dependencies=[Depends(require_staff(*checking.CHECKERS))],
)


async def _open(
    signed_in: tuple[User, uuid.UUID], payout_id: uuid.UUID, session: AsyncSession
) -> tuple[Payout, Merchant]:
    """Locks it: always the shop first, then the people, then the payout"""
    user, session_id = signed_in
    payout = await checking.find(payout_id, session)
    shop = await lock_merchant(payout.merchant_id, session)
    # Who approved it too, so their approval can't end while it is counted
    before = {by.id for _, by in await checking.approvals({payout.id}, session)}
    await lock_people(user, session_id, before, checking.CHECKERS, session)
    await checking.check_waits(payout, session)
    return payout, shop


@router.post("/{payout_id}/approve")
async def approve_payout(
    payout_id: uuid.UUID,
    data: PayoutApprove,
    signed_in: CurrentSession,
    session: DbSession,
) -> Message:
    user, _ = signed_in
    payout, shop = await _open(signed_in, payout_id, session)
    account = await checking.account_to_pay(payout, shop, session)
    if account.id != data.account_id:
        raise api_error(
            409,
            "The shop's account has changed since you opened this page",
            "Reload it, and check the new account",
        )
    before = [
        by.id
        for approval, by in await checking.approvals({payout.id}, session)
        if approval.account_id == account.id
    ]
    needed = checking.checks_needed(payout, user)
    if user.id in before and needed > 1:
        raise api_error(409, "You approved this already", "It waits for a colleague")
    # Before any change, because a wrong code is saved in the log
    await use_code(user, data.code, session)
    is_last = len(before) + 1 >= needed
    detail = cedis(payout.amount)
    if needed > 1:
        detail += f" ({len(before) + 1} of {needed})"
    record(user.id, Event.PAYOUT_APPROVED, session, merchant_id=shop.id, detail=detail)
    await checking.approve(payout, account, user.id, is_last, session)
    return Message(message="Sent" if is_last else "It waits for a colleague")


@router.post("/{payout_id}/refuse")
async def refuse_payout(
    payout_id: uuid.UUID,
    data: WhyStopped,
    signed_in: CurrentSession,
    session: DbSession,
) -> Message:
    """Its money goes back to the balance, and the shop's payouts are paused"""
    user, _ = signed_in
    payout, shop = await _open(signed_in, payout_id, session)
    if shop.paused == Paused.NOTHING:
        pausing.pause(
            shop, Paused.PAYOUTS, data.reason, data.about_fraud, by_check=True
        )
    await checking.refuse(payout, session)
    fraud = ", about fraud" if data.about_fraud else ""
    record(
        user.id,
        Event.PAYOUT_REFUSED,
        session,
        merchant_id=shop.id,
        detail=f"{cedis(payout.amount)}{fraud}. {without_private_parts(data.reason)}",
    )
    await session.commit()
    await checking.tell_refused(payout, None if data.about_fraud else data.reason)
    return Message(message="Refused")


async def list_to_check(user: User, session: AsyncSession) -> list[PayoutToCheck]:
    if user.staff_role not in checking.CHECKERS:
        return []
    waiting = await checking.list_waiting(session)
    shops = {
        shop.id: shop
        for shop in await find_merchants(
            {found.payout.merchant_id for found in waiting}, session
        )
    }
    return [
        PayoutToCheck(
            **found.payout.model_dump(),
            shop=ShopName.model_validate(
                shops[found.payout.merchant_id], from_attributes=True
            ),
            simulated=found.payout.provider == SIMULATOR,
            paused=shops[found.payout.merchant_id].paused != Paused.NOTHING,
            account=AccountToPay(
                **PayoutAccountView.of(found.account).model_dump(),
                since=found.account.starts_at or found.account.confirmed_at,
                stopped=found.account.stopped_at is not None,
                changes_at=found.change.starts_at if found.change else None,
            )
            if found.account
            else None,
            usual=found.usual,
            checks_needed=checking.checks_needed(found.payout, user),
            approved_by=[f"{u.first_name} {u.last_name}" for u in found.approved_by],
            approved_by_me=checking.checks_needed(found.payout, user) > 1
            and user.id in {u.id for u in found.approved_by},
        )
        for found in waiting
    ]
