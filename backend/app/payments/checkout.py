"""What customers use to pay. No account needed, so nothing private belongs here."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Request, status
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.app.auth.deps import DbSession
from backend.app.core.config import settings
from backend.app.core.errors import api_error
from backend.app.core.rate_limit import visitor_id
from backend.app.merchants.models import Merchant
from backend.app.merchants.service import get_by_code, get_merchant
from backend.app.payments import service, simulator
from backend.app.payments.models import Payment, PaymentStatus
from backend.app.payments.routes import IdempotencyKey
from backend.app.payments.schema import (
    PaymentRequest,
    PhoneAnswer,
    Receipt,
    Shop,
    hidden_phone,
)

router = APIRouter(tags=["checkout"])


async def find_shop(
    code: Annotated[str, Path(max_length=20, pattern=r"^[0-9a-z]+$")],
    session: DbSession,
) -> Merchant:
    merchant = await get_by_code(code, session)
    if merchant is None:
        raise api_error(404, "We can't find this shop", "Check the link or scan again")
    return merchant


def only_when_simulating() -> None:
    if settings.ENVIRONMENT == "production":
        raise api_error(404, "Not found")


FoundShop = Annotated[Merchant, Depends(find_shop)]


async def _receipt(payment: Payment, session: AsyncSession) -> Receipt:
    merchant = await get_merchant(payment.merchant_id, session)
    simulated = payment.provider == simulator.SIMULATOR
    waiting = simulated and payment.status == PaymentStatus.PENDING
    await session.commit()  # frees the connection before the simulator needs one
    return Receipt(
        **payment.model_dump(
            include={
                "id",
                "amount",
                "channel",
                "description",
                "status",
                "failure_reason",
                "created_at",
                "completed_at",
            }
        ),
        shop=Shop(code=merchant.code, business_name=merchant.business_name),
        customer_phone=hidden_phone(payment.customer_phone),
        simulated=simulated,
        simulated_phone=waiting and await simulator.is_waiting_for_phone(payment.id),
    )


@router.get("/shops/{code}")
async def get_shop(shop: FoundShop) -> Shop:
    return Shop(code=shop.code, business_name=shop.business_name)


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
    except service.OverLimit:
        # The shop's limits are its own business
        raise api_error(
            422,
            "This shop can't take that amount right now",
            "Try a smaller amount or ask the shop",
        )
    return await _receipt(payment, session)


@router.get("/receipts/{payment_id}")
async def get_receipt(payment_id: uuid.UUID, session: DbSession) -> Receipt:
    return await _receipt(await service.get_public_payment(payment_id, session), session)


@router.post(
    "/receipts/{payment_id}/simulated-phone",
    dependencies=[Depends(only_when_simulating)],
)
async def answer_simulated_phone(
    payment_id: uuid.UUID, data: PhoneAnswer, session: DbSession
) -> Receipt:
    payment = await service.get_public_payment(payment_id, session)
    if payment.provider == simulator.SIMULATOR:
        await session.commit()
        await simulator.answer(payment.id, data.approve)
        # Settle it now instead of at the next regular check
        await service.check_payment(payment.id, payment.provider)
        payment = await service.get_public_payment(payment_id, session)
    return await _receipt(payment, session)
