import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, status

from backend.app.auth.deps import DbSession
from backend.app.core.errors import api_error
from backend.app.ledger.service import merchant_balance
from backend.app.merchants.deps import require_permission
from backend.app.merchants.models import MerchantMember
from backend.app.merchants.permissions import Permission
from backend.app.payments import service
from backend.app.payments.periods import Period
from backend.app.payments.schema import (
    Balance,
    Home,
    PaymentPage,
    PaymentRequest,
    PaymentView,
)

router = APIRouter(prefix="/merchants/{merchant_id}", tags=["payments"])

CanRequest = Annotated[
    MerchantMember, Depends(require_permission(Permission.REQUEST_PAYMENT))
]
CanView = Annotated[
    MerchantMember, Depends(require_permission(Permission.VIEW_PAYMENTS))
]
CanViewBalance = Annotated[
    MerchantMember, Depends(require_permission(Permission.VIEW_BALANCE))
]
# The same value again returns the first payment, so a retry never charges twice
IdempotencyKey = Annotated[
    str, Header(min_length=8, max_length=100, pattern=r"^[\x21-\x7e]+$")
]


@router.post("/payments", status_code=status.HTTP_201_CREATED)
async def request_payment(
    data: PaymentRequest,
    member: CanRequest,
    session: DbSession,
    idempotency_key: IdempotencyKey,
) -> PaymentView:
    try:
        payment = await service.request_payment(
            member.merchant_id, data, idempotency_key, member.user_id, session
        )
    except service.OverLimit as e:
        raise api_error(422, e.message, e.action)
    return PaymentView.model_validate(payment, from_attributes=True)


@router.get("/home")
async def get_home(
    member: CanView, session: DbSession, period: Period = Period.TODAY
) -> Home:
    total, count, payments, newest = await service.home(
        member.merchant_id, period, session
    )
    return Home.model_validate(
        {
            "period": period,
            "total": total,
            "count": count,
            "payments": payments,
            "newest_paid": newest,
        },
        from_attributes=True,
    )


@router.get("/payments")
async def list_payments(
    member: CanView,
    session: DbSession,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    before: uuid.UUID | None = None,
) -> PaymentPage:
    payments, next = await service.list_payments(
        member.merchant_id, limit, before, session
    )
    return PaymentPage(
        payments=[PaymentView.model_validate(p, from_attributes=True) for p in payments],
        next=next,
    )


@router.get("/payments/{payment_id}")
async def get_payment(
    payment_id: uuid.UUID, member: CanView, session: DbSession
) -> PaymentView:
    payment = await service.get_payment(member.merchant_id, payment_id, session)
    return PaymentView.model_validate(payment, from_attributes=True)


@router.get("/balance")
async def get_balance(member: CanViewBalance, session: DbSession) -> Balance:
    return Balance(balance=await merchant_balance(member.merchant_id, session))
