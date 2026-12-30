import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from backend.app.auth.deps import CurrentUser, DbSession
from backend.app.auth.schema import Message
from backend.app.merchants.deps import require_permission
from backend.app.merchants.models import MerchantMember
from backend.app.merchants.permissions import Permission
from backend.app.payments.schema import PaymentPage, PaymentView
from backend.app.payments.service import list_payments
from backend.app.payouts import payday, service
from backend.app.payouts.institutions import BANKS
from backend.app.payouts.schema import (
    AccountDetails,
    Bank,
    ConfirmCode,
    NextPayout,
    PayoutAccountPage,
    PayoutAccountView,
    PayoutPage,
    PayoutView,
)

router = APIRouter(prefix="/merchants/{merchant_id}", tags=["payouts"])

CanView = Annotated[
    MerchantMember, Depends(require_permission(Permission.VIEW_BALANCE))
]
CanManage = Annotated[
    MerchantMember, Depends(require_permission(Permission.MANAGE_PAYOUTS))
]


@router.get("/payout-account")
async def get_payout_account(member: CanView, session: DbSession) -> PayoutAccountPage:
    account, change = await service.get_accounts(member.merchant_id, session)
    return PayoutAccountPage(
        account=PayoutAccountView.of(account) if account else None,
        change=PayoutAccountView.of(change) if change else None,
        banks=[Bank(code=code, name=name) for code, name in BANKS.items()],
    )


@router.post("/payout-account/checks", status_code=status.HTTP_201_CREATED)
async def look_up(
    data: AccountDetails, member: CanManage, session: DbSession
) -> PayoutAccountView:
    """Shows whose account it is. Nothing changes until it is confirmed."""
    draft = await service.look_up(
        member.merchant_id, member.user_id, data.institution, data.number, session
    )
    return PayoutAccountView.of(draft)


@router.post("/payout-account/checks/{id}/code")
async def send_code(
    id: uuid.UUID, member: CanManage, user: CurrentUser, session: DbSession
) -> Message:
    await service.send_code(member.merchant_id, id, user, session)
    return Message(message="We sent you a code")


@router.post("/payout-account/checks/{id}/confirm")
async def confirm(
    id: uuid.UUID, data: ConfirmCode, member: CanManage, session: DbSession
) -> PayoutAccountView:
    account = await service.confirm(
        member.merchant_id, id, member.user_id, data.code, session
    )
    return PayoutAccountView.of(account)


@router.post("/payout-account/{id}/use-again")
async def use_again(
    id: uuid.UUID, member: CanManage, session: DbSession
) -> PayoutAccountView:
    account = await service.use_again(member.merchant_id, id, session)
    return PayoutAccountView.of(account)


@router.post("/payout-account/{id}/cancel")
async def cancel_change(
    id: uuid.UUID, member: CanManage, session: DbSession
) -> Message:
    await service.cancel_change(member.merchant_id, id, session)
    return Message(message="Your payouts stay on the account you use now")


Limit = Annotated[int, Query(ge=1, le=100)]


@router.get("/payouts")
async def list_payouts(
    member: CanView,
    session: DbSession,
    limit: Limit = 25,
    before: uuid.UUID | None = None,
) -> PayoutPage:
    payouts, next = await payday.list_payouts(
        member.merchant_id, limit, before, session
    )
    return PayoutPage(payouts=[PayoutView.of(*p) for p in payouts], next=next)


@router.get("/payouts/next")
async def get_next_payout(member: CanView, session: DbSession) -> NextPayout:
    return await payday.next_payout(member.merchant_id, session)


@router.get("/payouts/{payout_id}/payments")
async def list_payout_payments(
    payout_id: uuid.UUID,
    member: CanView,
    session: DbSession,
    limit: Limit = 25,
    before: uuid.UUID | None = None,
) -> PaymentPage:
    """The payments that a payout covers"""
    await payday.get_payout(member.merchant_id, payout_id, session)
    payments, next = await list_payments(
        member.merchant_id, limit, before, None, None, session, payout_id
    )
    return PaymentPage(
        payments=[
            PaymentView.model_validate(p, from_attributes=True) for p in payments
        ],
        next=next,
    )
