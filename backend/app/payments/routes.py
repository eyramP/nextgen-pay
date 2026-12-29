import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, status

from backend.app.auth.deps import DbSession
from backend.app.core.errors import api_error
from backend.app.ledger.service import merchant_balance
from backend.app.merchants.deps import require_permission
from backend.app.merchants.models import MerchantMember
from backend.app.merchants.permissions import Permission
from backend.app.payments import requests, service
from backend.app.payments.limits import OverLimit
from backend.app.payments.models import AmountRequest, PaymentStatus, RequestStatus
from backend.app.payments.periods import Period
from backend.app.payments.schema import (
    AmountRequestList,
    AmountRequestView,
    Balance,
    Home,
    NewAmountRequest,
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
    except OverLimit as e:
        raise api_error(422, e.message, e.action)
    return PaymentView.model_validate(payment, from_attributes=True)


@router.get("/home")
async def get_home(
    member: CanView,
    session: DbSession,
    period: Period = Period.TODAY,
    # Instead of the period
    day: Annotated[date | None, Query(ge=date(2020, 1, 1), le=date(2100, 1, 1))] = None,
) -> Home:
    return Home.model_validate(
        await service.home(member.merchant_id, period, day, session),
        from_attributes=True,
    )


@router.get("/payments")
async def list_payments(
    member: CanView,
    session: DbSession,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    before: uuid.UUID | None = None,
    period: Period | None = None,
    status: PaymentStatus | None = None,
) -> PaymentPage:
    payments, next = await service.list_payments(
        member.merchant_id, limit, before, period, status, session
    )
    return PaymentPage(
        payments=[
            PaymentView.model_validate(p, from_attributes=True) for p in payments
        ],
        next=next,
    )


@router.get("/payments/{payment_id}")
async def get_payment(
    payment_id: uuid.UUID, member: CanView, session: DbSession
) -> PaymentView:
    payment = await service.get_payment(member.merchant_id, payment_id, session)
    return PaymentView.model_validate(payment, from_attributes=True)


def _request_view(request: AmountRequest, status: RequestStatus) -> AmountRequestView:
    return AmountRequestView(**request.model_dump(), status=status)


@router.post("/requests", status_code=status.HTTP_201_CREATED)
async def create_request(
    data: NewAmountRequest, member: CanRequest, session: DbSession
) -> AmountRequestView:
    try:
        made = await requests.create(
            member.merchant_id, data.amount, data.note, member.user_id, session
        )
    except OverLimit as e:
        raise api_error(422, e.message, e.action)
    return _request_view(*made)


@router.get("/requests")
async def list_requests(
    member: CanView,
    session: DbSession,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> AmountRequestList:
    found, more = await requests.latest(member.merchant_id, limit, session)
    return AmountRequestList(requests=[_request_view(*r) for r in found], more=more)


@router.post("/requests/{request_id}/cancel")
async def cancel_request(
    request_id: uuid.UUID, member: CanRequest, session: DbSession
) -> AmountRequestView:
    return _request_view(
        *await requests.cancel(member.merchant_id, request_id, session)
    )


@router.get("/balance")
async def get_balance(member: CanViewBalance, session: DbSession) -> Balance:
    return Balance(balance=await merchant_balance(member.merchant_id, session))
