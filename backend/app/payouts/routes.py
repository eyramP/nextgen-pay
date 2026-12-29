import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, status

from backend.app.auth.deps import CurrentUser, DbSession
from backend.app.auth.schema import Message
from backend.app.merchants.deps import require_permission
from backend.app.merchants.models import MerchantMember
from backend.app.merchants.permissions import Permission
from backend.app.payouts import service
from backend.app.payouts.institutions import BANKS
from backend.app.payouts.schema import (
    AccountDetails,
    Bank,
    ConfirmCode,
    PayoutAccountPage,
    PayoutAccountView,
)

router = APIRouter(prefix="/merchants/{merchant_id}/payout-account", tags=["payouts"])

CanView = Annotated[
    MerchantMember, Depends(require_permission(Permission.VIEW_BALANCE))
]
CanManage = Annotated[
    MerchantMember, Depends(require_permission(Permission.MANAGE_PAYOUTS))
]


@router.get("")
async def get_payout_account(member: CanView, session: DbSession) -> PayoutAccountPage:
    account = await service.get_account(member.merchant_id, session)
    return PayoutAccountPage(
        account=PayoutAccountView.of(account) if account else None,
        banks=[Bank(code=code, name=name) for code, name in BANKS.items()],
    )


@router.post("/checks", status_code=status.HTTP_201_CREATED)
async def look_up(
    data: AccountDetails, member: CanManage, session: DbSession
) -> PayoutAccountView:
    """Shows whose account it is. Nothing changes until it is confirmed."""
    draft = await service.look_up(
        member.merchant_id, member.user_id, data.institution, data.number, session
    )
    return PayoutAccountView.of(draft)


@router.post("/checks/{id}/code")
async def send_code(
    id: uuid.UUID, member: CanManage, user: CurrentUser, session: DbSession
) -> Message:
    await service.send_code(member.merchant_id, id, user, session)
    return Message(message="We sent you a code")


@router.post("/checks/{id}/confirm")
async def confirm(
    id: uuid.UUID, data: ConfirmCode, member: CanManage, session: DbSession
) -> PayoutAccountView:
    account = await service.confirm(
        member.merchant_id, id, member.user_id, data.code, session
    )
    return PayoutAccountView.of(account)
