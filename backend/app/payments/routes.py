import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, status

from backend.app.auth.deps import DbSession
from backend.app.auth.service import full_names
from backend.app.core.errors import api_error
from backend.app.ledger.service import merchant_balance
from backend.app.merchants import pausing
from backend.app.merchants.deps import allows, require_permission
from backend.app.merchants.models import MerchantMember
from backend.app.merchants.permissions import Permission
from backend.app.merchants.service import get_merchant
from backend.app.payments import refunds, requests, service
from backend.app.payments.limits import OverLimit
from backend.app.payments.models import (
    AmountRequest,
    PaymentStatus,
    Refund,
    RequestStatus,
)
from backend.app.payments.periods import Period
from backend.app.payments.schema import (
    AmountRequestList,
    AmountRequestView,
    Balance,
    Home,
    NewAmountRequest,
    NewRefund,
    PaymentPage,
    PaymentRequest,
    PaymentView,
    RefundList,
    RefundView,
)
from backend.app.payments.simulator import SIMULATOR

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
CanRefund = Annotated[MerchantMember, Depends(require_permission(Permission.REFUND))]
ADay = Annotated[date | None, Query(ge=date(2020, 1, 1), le=date(2100, 1, 1))]
# The same value again returns the first payment or refund, so a retry never moves money twice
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
    day: ADay = None,
    # For the calendar, any day in it. Or else the month of the day, or this month
    month: ADay = None,
) -> Home:
    return Home.model_validate(
        {
            **await service.home(member.merchant_id, period, day, month, session),
            **await refunds.on_home(
                member.merchant_id,
                period,
                day,
                allows(member, Permission.REFUND),
                session,
            ),
            "pause": pausing.shown_to(
                member, await get_merchant(member.merchant_id, session)
            ),
        },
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


async def _refund_views(found: list[Refund], session: DbSession) -> list[RefundView]:
    names = await full_names({r.made_by for r in found if r.made_by}, session)
    return [
        RefundView(
            **r.model_dump(exclude={"made_by"}),
            made_by=names.get(r.made_by),
            simulated=r.provider == SIMULATOR,
        )
        for r in found
    ]


@router.get("/payments/{payment_id}/refunds")
async def list_refunds(
    payment_id: uuid.UUID, member: CanView, session: DbSession
) -> RefundList:
    payment = await service.get_payment(member.merchant_id, payment_id, session)
    return RefundList(
        refunds=await _refund_views(
            await refunds.list_refunds(payment_id, session), session
        ),
        refundable=refunds.refundable(payment),
    )


@router.post("/payments/{payment_id}/refunds", status_code=status.HTTP_201_CREATED)
async def refund_payment(
    payment_id: uuid.UUID,
    data: NewRefund,
    member: CanRefund,
    session: DbSession,
    idempotency_key: IdempotencyKey,
) -> RefundView:
    refund = await refunds.create(
        member.merchant_id,
        payment_id,
        data.amount,
        idempotency_key,
        member.user_id,
        session,
    )
    return (await _refund_views([refund], session))[0]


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
