import asyncio
import uuid
from datetime import date, datetime, timedelta

from sqlalchemy import Date, and_, cast, func, tuple_
from sqlmodel import col, select, update
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.app.auth.models import utc_now
from backend.app.core.config import settings
from backend.app.core.db import async_session
from backend.app.core.errors import api_error
from backend.app.core.logging import get_logger
from backend.app.core.money import cedis, percentage_fee
from backend.app.core.rate_limit import limit_checkouts, limit_prompts
from backend.app.ledger import service as ledger
from backend.app.merchants.models import Merchant
from backend.app.merchants.service import lock_merchant
from backend.app.payments.models import FailureReason, Payment, PaymentStatus
from backend.app.payments.periods import Period, day_range, month_range, period_range
from backend.app.payments.providers import (
    ChargeResult,
    ChargeStatus,
    ProviderUnavailable,
    get_provider,
)
from backend.app.payments.schema import PaymentRequest
from backend.app.payments.simulator import SIMULATOR

logger = get_logger()

PROVIDER_TIMEOUT_SECONDS = 10
# A payment the provider still does not know after this long never reached it.
# Must be well over the timeout above
NOT_SENT_AFTER = timedelta(minutes=1)
CHECK_BATCH = 50
CHECKS_AT_ONCE = 5
HOME_PAYMENTS = 10


class OverLimit(Exception):
    """The merchant cannot take this payment. The text is for the merchant only."""

    def __init__(self, message: str, action: str) -> None:
        super().__init__(message)
        self.message = message
        self.action = action


def _next_check(created_at: datetime, now: datetime) -> datetime:
    """Often at first, then less, but never giving up"""
    age = now - created_at
    if age < timedelta(minutes=5):
        return now + timedelta(seconds=5)
    if age < timedelta(hours=1):
        return now + timedelta(minutes=1)
    return now + timedelta(minutes=10)


async def _check_limits(
    merchant: Merchant, amount: int, visitor: str | None, session: AsyncSession
) -> None:
    """Needs the merchant locked, so payments made at once cannot pass together"""
    if amount > merchant.payment_limit:
        raise OverLimit(
            f"One payment can be up to {cedis(merchant.payment_limit)}",
            "Enter a smaller amount",
        )
    # Ghana keeps UTC all year, so this is midnight there
    midnight = utc_now().replace(hour=0, minute=0, second=0, microsecond=0)
    unpaid_by_visitor = and_(
        Payment.status == PaymentStatus.PENDING, Payment.visitor == visitor
    )
    result = await session.exec(
        select(
            func.coalesce(func.sum(Payment.amount), 0),
            func.coalesce(func.sum(Payment.amount).filter(unpaid_by_visitor), 0),
        ).where(
            Payment.merchant_id == merchant.id,
            Payment.created_at >= midnight,
            Payment.status != PaymentStatus.FAILED,
        )
    )
    today, unpaid = map(int, result.one())
    left = max(merchant.daily_limit - today, 0)
    if amount > left:
        raise OverLimit(
            f"You can take {cedis(left)} more today",
            f"Your daily limit is {cedis(merchant.daily_limit)}",
        )
    # Unpaid attempts hold part of the daily limit, so nobody may hold all of it
    if visitor and unpaid + amount > merchant.daily_limit // 2:
        raise OverLimit("This customer has too much waiting", "Finish those first")


async def request_payment(
    merchant_id: uuid.UUID,
    data: PaymentRequest,
    idempotency_key: str,
    requested_by: uuid.UUID | None,
    session: AsyncSession,
    visitor: str | None = None,
) -> Payment:
    """Ask a customer to pay. Repeating a request returns the first payment.

    A visitor is a customer who started this without the shop, so has tighter limits.
    """
    if settings.ENVIRONMENT == "production":
        # Only the simulator exists, and it must never look like real money
        raise api_error(503, "Payments are not switched on yet")

    merchant = await lock_merchant(merchant_id, session)
    existing = (
        await session.exec(
            select(Payment).where(
                Payment.merchant_id == merchant_id,
                Payment.idempotency_key == idempotency_key,
            )
        )
    ).first()
    if existing:
        if any(getattr(existing, k) != v for k, v in data.model_dump().items()):
            raise api_error(
                409,
                "This request was already used for a different payment",
                "Start the payment again",
            )
        return existing

    if visitor:
        await limit_checkouts(visitor, merchant_id)
    await _check_limits(merchant, data.amount, visitor, session)
    await limit_prompts(data.customer_phone)
    now = utc_now()
    payment = Payment(
        merchant_id=merchant_id,
        requested_by=requested_by,
        visitor=visitor,
        idempotency_key=idempotency_key,
        fee=percentage_fee(data.amount, merchant.fee_bps),
        provider=SIMULATOR,
        created_at=now,
        next_check_at=_next_check(now, now),
        **data.model_dump(),
    )
    session.add(payment)
    # Saved before the customer is asked, so no charge can exist without a record.
    # This also frees the connection while we wait for the provider
    await session.commit()

    try:
        async with asyncio.timeout(PROVIDER_TIMEOUT_SECONDS):
            result = await get_provider(payment.provider).charge(
                payment.id, payment.amount, payment.channel, payment.customer_phone
            )
    except (ProviderUnavailable, TimeoutError):
        # The customer may have been asked. The regular checks will find out
        logger.warning(f"No answer when sending payment {payment.id}")
        return payment
    except Exception as e:
        # The payment is saved, so an error here would invite a second one
        logger.opt(exception=e).error(f"Could not send payment {payment.id}")
        return payment
    return await apply_result(payment.id, result, session)


async def apply_result(
    payment_id: uuid.UUID, result: ChargeResult, session: AsyncSession
) -> Payment:
    """Save what the provider said. Safe to repeat, in any order and at once."""
    payment = (
        await session.exec(
            select(Payment)
            .where(Payment.id == payment_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).one()

    if result.status == ChargeStatus.PAID and payment.status != PaymentStatus.PAID:
        if result.amount != payment.amount:
            # Left pending on purpose: a person has to look at this
            logger.error(
                f"Payment {payment.id} is for {payment.amount} pesewas, "
                f"but {payment.provider} took {result.amount}"
            )
        else:
            # Also when we had marked it failed: the money did arrive
            payment.status = PaymentStatus.PAID
            payment.failure_reason = None
            payment.completed_at = utc_now()
            await ledger.record(
                f"payment:{payment.id}",
                {
                    ledger.provider_account(payment.provider): payment.amount,
                    ledger.merchant_account(payment.merchant_id): payment.fee
                    - payment.amount,
                    ledger.FEES: -payment.fee,
                },
                session,
            )
    elif result.status == ChargeStatus.FAILED:
        if payment.status == PaymentStatus.PENDING:
            _fail(payment, result.reason or FailureReason.DECLINED)
        elif payment.status == PaymentStatus.PAID:
            logger.error(f"{payment.provider} now says paid {payment.id} failed")
    elif (
        result.status == ChargeStatus.UNKNOWN
        and payment.status == PaymentStatus.PENDING
        and utc_now() - payment.created_at > NOT_SENT_AFTER
    ):
        _fail(payment, FailureReason.NOT_SENT)

    await session.commit()
    return payment


def _fail(payment: Payment, reason: FailureReason) -> None:
    payment.status = PaymentStatus.FAILED
    payment.failure_reason = reason
    payment.completed_at = utc_now()


async def check_payment(payment_id: uuid.UUID, provider: str) -> None:
    """Ask the provider once and save the answer. Never raises."""
    try:
        async with asyncio.timeout(PROVIDER_TIMEOUT_SECONDS):
            result = await get_provider(provider).check(payment_id)
        async with async_session() as session:
            await apply_result(payment_id, result, session)
    except (ProviderUnavailable, TimeoutError):
        logger.warning(f"No answer when checking payment {payment_id}")
    except Exception as e:
        # One broken payment must not hold up the others
        logger.opt(exception=e).error(f"Could not check payment {payment_id}")


async def check_pending_payments() -> int:
    """Ask the provider about payments that are due a check. Returns how many."""
    now = utc_now()
    async with async_session() as session:
        due = (
            await session.exec(
                select(Payment.id, Payment.provider, Payment.created_at)
                .where(
                    Payment.status == PaymentStatus.PENDING,
                    Payment.next_check_at <= now,
                )
                .order_by(col(Payment.next_check_at))
                .limit(CHECK_BATCH)
                # Two workers never take the same payments
                .with_for_update(skip_locked=True)
            )
        ).all()
        for id, _, created_at in due:
            await session.exec(
                update(Payment)
                .where(col(Payment.id) == id)
                .values(next_check_at=_next_check(created_at, now))
            )
        await session.commit()

    slots = asyncio.Semaphore(CHECKS_AT_ONCE)

    async def check(id: uuid.UUID, provider: str) -> None:
        async with slots:
            await check_payment(id, provider)

    await asyncio.gather(*(check(id, provider) for id, provider, _ in due))
    return len(due)


async def get_payment(
    merchant_id: uuid.UUID, payment_id: uuid.UUID, session: AsyncSession
) -> Payment:
    payment = (
        await session.exec(
            select(Payment).where(
                Payment.id == payment_id, Payment.merchant_id == merchant_id
            )
        )
    ).first()
    if payment is None:
        raise api_error(404, "Payment not found")
    return payment


async def get_public_payment(payment_id: uuid.UUID, session: AsyncSession) -> Payment:
    """For the customer's receipt: whoever has the random id may see it"""
    payment = await session.get(Payment, payment_id, populate_existing=True)
    if payment is None:
        raise api_error(404, "Payment not found")
    return payment


async def home(
    merchant_id: uuid.UUID, period: Period, day: date | None, session: AsyncSession
) -> dict:
    """Everything on the shop's first page, for a period or for one day.

    A payment belongs to the day it was paid, not the day it was asked for.
    """
    now = utc_now()
    moment = func.coalesce(Payment.completed_at, Payment.created_at)
    start, end = day_range(day) if day else period_range(period, now)
    if day or period == Period.LAST_MONTH:
        month, next_month = month_range(start.date())
    else:
        month, next_month = month_range(now.date())
    mine = Payment.merchant_id == merchant_id
    paid = Payment.status == PaymentStatus.PAID
    in_period = and_(mine, moment >= start, moment < end)
    latest_first = (moment.desc(), col(Payment.id).desc())

    total, count = (
        await session.exec(
            select(func.coalesce(func.sum(Payment.amount), 0), func.count()).where(
                in_period, paid
            )
        )
    ).one()
    payments = await session.exec(
        select(Payment).where(in_period).order_by(*latest_first).limit(HOME_PAYMENTS)
    )
    newest = await session.exec(
        select(Payment).where(mine, paid).order_by(*latest_first).limit(1)
    )
    paid_on = cast(func.timezone("UTC", moment), Date)
    days = await session.exec(
        select(paid_on, func.sum(Payment.amount))
        .where(mine, paid, moment >= month, moment < next_month)
        .group_by(paid_on)
        .order_by(paid_on)
    )
    return {
        "period": None if day else period,
        "day": day,
        "total": total,
        "count": count,
        "payments": payments.all(),
        "newest_paid": newest.first(),
        "today": now.date(),
        "month": month.date(),
        "days": [{"day": paid_day, "total": sales} for paid_day, sales in days],
    }


async def list_payments(
    merchant_id: uuid.UUID,
    limit: int,
    before: uuid.UUID | None,
    session: AsyncSession,
) -> tuple[list[Payment], uuid.UUID | None]:
    """Newest first. Also returns where the next page starts, if there is one."""
    newest_first = tuple_(col(Payment.created_at), col(Payment.id))
    query = select(Payment).where(Payment.merchant_id == merchant_id)
    if before:
        last = await get_payment(merchant_id, before, session)
        query = query.where(newest_first < tuple_(last.created_at, last.id))
    query = query.order_by(
        col(Payment.created_at).desc(), col(Payment.id).desc()
    ).limit(limit + 1)
    found = list((await session.exec(query)).all())
    page = found[:limit]
    return page, page[-1].id if len(found) > limit else None
