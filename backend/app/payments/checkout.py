"""What customers use to pay. No account needed, so nothing private belongs here."""

import uuid
from collections.abc import Awaitable, Callable
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Request, status
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.app.auth.deps import DbSession
from backend.app.auth.schema import Message
from backend.app.core.config import settings
from backend.app.core.errors import api_error
from backend.app.core.idempotency import IdempotencyKey
from backend.app.core.rate_limit import limit_follows, visitor_id
from backend.app.merchants.models import Merchant, Paused
from backend.app.merchants.service import get_by_code, get_merchant
from backend.app.notifications import service as notifications
from backend.app.notifications.schema import Installation
from backend.app.payments import refunds, requests, service, simulator
from backend.app.payments.limits import OverLimit
from backend.app.payments.models import (
    AmountRequest,
    Payment,
    PaymentStatus,
    RefundStatus,
)
from backend.app.payments.schema import (
    CardAnswer,
    Payer,
    PaymentRequest,
    PhoneAnswer,
    PublicAmountRequest,
    Receipt,
    ReceiptRefund,
    Shop,
)

router = APIRouter(tags=["checkout"])


Code = Annotated[str, Path(max_length=20, pattern=r"^[0-9a-z]+$")]


async def find_shop(code: Code, session: DbSession) -> Merchant:
    merchant = await get_by_code(code, session)
    if merchant is None:
        raise api_error(404, "We can't find this shop", "Check the link or scan again")
    return merchant


def only_when_simulating() -> None:
    if settings.ENVIRONMENT == "production":
        raise api_error(404, "Not found")


FoundShop = Annotated[Merchant, Depends(find_shop)]


def _shop(merchant: Merchant) -> Shop:
    return Shop(
        code=merchant.code,
        business_name=merchant.business_name,
        takes_payments=merchant.paused != Paused.ALL,
    )


async def _receipt(payment: Payment, session: AsyncSession) -> Receipt:
    merchant = await get_merchant(payment.merchant_id, session)
    request = payment.request_id and await session.get(
        AmountRequest, payment.request_id
    )
    simulated = payment.provider == simulator.SIMULATOR
    made = await refunds.list_refunds(payment.id, session) if payment.refunded else []
    refunded = [
        ReceiptRefund(amount=r.amount, completed_at=r.completed_at)
        for r in made
        if r.status == RefundStatus.REFUNDED and r.completed_at
    ]
    await session.commit()  # frees the connection before the simulator needs one
    waiting_for = (
        await simulator.waiting_for(payment.id)
        if simulated and payment.status == PaymentStatus.PENDING
        else None
    )
    return Receipt(
        **payment.model_dump(
            include={
                "id",
                "amount",
                "channel",
                "customer_phone",
                "card_brand",
                "card_last4",
                "description",
                "status",
                "failure_reason",
                "created_at",
                "completed_at",
            }
        ),
        shop=_shop(merchant),
        request=request.code if request else None,
        refunds=refunded,
        can_change=refunds.can_change(payment, made),
        simulated=simulated,
        simulated_phone=waiting_for == "phone",
        simulated_card=waiting_for == "card",
    )


@router.get("/shops/{code}")
async def get_shop(shop: FoundShop) -> Shop:
    return _shop(shop)


@router.post("/shops/{code}/payments", status_code=status.HTTP_201_CREATED)
async def pay_shop(
    data: PaymentRequest,
    shop: FoundShop,
    request: Request,
    session: DbSession,
    idempotency_key: IdempotencyKey,
) -> Receipt:
    try:
        payment = await service.request_payment(
            shop.id, data, idempotency_key, None, session, visitor_id(request)
        )
    except OverLimit:
        # The shop's limits are its own business
        raise api_error(
            422,
            "This shop can't take that amount right now",
            "Try a smaller amount or ask the shop",
        )
    return await _receipt(payment, session)


@router.get("/requests/{code}")
async def get_request(code: Code, session: DbSession) -> PublicAmountRequest:
    asked, asked_status = await requests.get_by_code(code, session)
    shop = await get_merchant(asked.merchant_id, session)
    return PublicAmountRequest(
        code=asked.code,
        shop=_shop(shop),
        amount=asked.amount,
        note=asked.note,
        status=asked_status,
    )


@router.post("/requests/{code}/payments", status_code=status.HTTP_201_CREATED)
async def pay_request(
    payer: Payer,
    code: Code,
    request: Request,
    session: DbSession,
    idempotency_key: IdempotencyKey,
) -> Receipt:
    asked, _ = await requests.get_by_code(code, session)
    try:
        payment = await service.request_payment(
            asked.merchant_id,
            # The amount is the shop's, whatever the customer sends
            PaymentRequest(
                **payer.model_dump(), amount=asked.amount, description=asked.note
            ),
            idempotency_key,
            None,
            session,
            visitor_id(request),
            asked.id,
        )
    except OverLimit:
        raise api_error(
            422, "This shop can't take this payment right now", "Please ask the shop"
        )
    return await _receipt(payment, session)


@router.get("/receipts/{payment_id}")
async def get_receipt(payment_id: uuid.UUID, session: DbSession) -> Receipt:
    return await _receipt(
        await service.get_public_payment(payment_id, session), session
    )


@router.post("/receipts/{payment_id}/followers")
async def follow_payment(
    payment_id: uuid.UUID, data: Installation, request: Request, session: DbSession
) -> Message:
    payment = await service.get_public_payment(payment_id, session)
    await limit_follows(visitor_id(request), payment.merchant_id)
    made = await refunds.list_refunds(payment.id, session)
    if not refunds.can_change(payment, made):
        raise api_error(409, "Nothing more will happen to this payment")
    await notifications.follow(payment.id, data.installation_id, session)
    return Message(message="We will tell you about this payment")


@router.post("/receipts/{payment_id}/followers/forget")
async def unfollow_payment(
    payment_id: uuid.UUID, data: Installation, session: DbSession
) -> Message:
    await notifications.unfollow(payment_id, data.installation_id, session)
    return Message(message="We won't tell you about this payment any more")


@router.post(
    "/receipts/{payment_id}/simulated-phone",
    dependencies=[Depends(only_when_simulating)],
)
async def answer_simulated_phone(
    payment_id: uuid.UUID, data: PhoneAnswer, session: DbSession
) -> Receipt:
    return await _answer(
        payment_id, lambda: simulator.answer(payment_id, data.approve), session
    )


@router.post(
    "/receipts/{payment_id}/simulated-card",
    dependencies=[Depends(only_when_simulating)],
)
async def choose_simulated_card(
    payment_id: uuid.UUID, data: CardAnswer, session: DbSession
) -> Receipt:
    return await _answer(
        payment_id, lambda: simulator.choose_card(payment_id, data.card), session
    )


async def _answer(
    payment_id: uuid.UUID, tell: Callable[[], Awaitable[None]], session: AsyncSession
) -> Receipt:
    payment = await service.get_public_payment(payment_id, session)
    if payment.provider == simulator.SIMULATOR:
        await session.commit()
        await tell()
        # Settle it now instead of at the next regular check
        await service.check_payment(payment.id, payment.provider)
        payment = await service.get_public_payment(payment_id, session)
    return await _receipt(payment, session)
