import asyncio
import re
import uuid
from datetime import date, datetime, timedelta
from typing import NamedTuple

from sqlalchemy import (
    ColumnElement,
    Date,
    ScalarSelect,
    Select,
    and_,
    case,
    cast,
    func,
    or_,
    tuple_,
)
from sqlmodel import col, select, update
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.app.auth.models import utc_now
from backend.app.core.config import settings
from backend.app.core.db import async_session
from backend.app.core.errors import api_error
from backend.app.core.logging import get_logger
from backend.app.core.money import percentage_fee
from backend.app.core.rate_limit import limit_checkouts, limit_prompts
from backend.app.ledger import service as ledger
from backend.app.merchants.service import is_checked_business, lock_merchant
from backend.app.notifications.service import Event, notify, record_news
from backend.app.payments.limits import check_limits, check_not_paused
from backend.app.payments.models import (
    FailureReason,
    Payment,
    PaymentStatus,
    Refund,
    RefundStatus,
)
from backend.app.payments.periods import Period, month_range, period_range, view_range
from backend.app.payments.providers import (
    NOT_SENT_AFTER,
    ChargeResult,
    ChargeStatus,
    ProviderUnavailable,
    get_provider,
    next_check,
)
from backend.app.payments.requests import check_open
from backend.app.payments.schema import PaymentRequest
from backend.app.payments.simulator import SIMULATOR

logger = get_logger()

PROVIDER_TIMEOUT_SECONDS = 10
CHECK_BATCH = 50
CHECKS_AT_ONCE = 5
HOME_PAYMENTS = 10
# When it finished, or started while it is still waiting
MOMENT = func.coalesce(Payment.completed_at, Payment.created_at)
# What is held after refunds, which lower it in proportion
HELD = Payment.held - Payment.held * Payment.refunded // Payment.amount
# More was refunded than the shop got, because our fee is not returned. The rest comes
# from other sales, so such a payment never waits for a later payout
_OVERDRAWN = Payment.refunded > Payment.amount - Payment.fee


async def request_payment(
    merchant_id: uuid.UUID,
    data: PaymentRequest,
    idempotency_key: str,
    requested_by: uuid.UUID | None,
    session: AsyncSession,
    visitor: str | None = None,
    request_id: uuid.UUID | None = None,
) -> Payment:
    """Ask a customer to pay. Repeating a request returns the first payment.

    A visitor is a customer who started this without the shop, so has tighter limits.
    With a request_id, this is an attempt to pay that request for an exact amount.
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
        asked = {**data.model_dump(), "request_id": request_id}
        if any(getattr(existing, k) != v for k, v in asked.items()):
            raise api_error(
                409,
                "This request was already used for a different payment",
                "Start the payment again",
            )
        return existing

    check_not_paused(merchant, by_customer=visitor is not None)
    if request_id:
        # First, so waiting for someone else to finish doesn't use up a try
        await check_open(request_id, session)
    if visitor:
        await limit_checkouts(visitor, merchant_id)
    await check_limits(merchant, data.amount, visitor, session)
    if data.customer_phone:
        await limit_prompts(data.customer_phone)
    now = utc_now()
    payment = Payment(
        merchant_id=merchant_id,
        requested_by=requested_by,
        visitor=visitor,
        request_id=request_id,
        idempotency_key=idempotency_key,
        fee=percentage_fee(data.amount, merchant.fee_bps),
        provider=SIMULATOR,
        created_at=now,
        next_check_at=next_check(now, now),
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
    before = payment.status

    if result.card and payment.status != PaymentStatus.PAID:
        payment.card_brand = result.card.brand
        payment.card_last4 = result.card.last4

    if result.status == ChargeStatus.PAID and payment.status != PaymentStatus.PAID:
        if result.amount != payment.amount:
            # Left pending on purpose: a person has to look at this
            logger.error(
                f"Payment {payment.id} is for {payment.amount} pesewas, "
                f"but {payment.provider} took {result.amount}"
            )
        else:
            # Also when we had marked it failed: the money did arrive
            await save_paid(payment, utc_now(), session)
            if payment.request_id:
                await _report_paid_twice(payment, session)
            await record_news(
                Event.PAYMENT_RECEIVED,
                payment.merchant_id,
                payment.id,
                payment.amount,
                session,
                simulated=payment.provider == SIMULATOR,
                payment_id=payment.id,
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
    if payment.status != before:
        _tell(payment)
    return payment


async def save_paid(payment: Payment, at: datetime, session: AsyncSession) -> None:
    """The money arrived at this moment. The caller commits it.

    Only for apply_result, and for the practice shop, whose payments are in the past.
    """
    payment.status = PaymentStatus.PAID
    payment.failure_reason = None
    payment.completed_at = at
    await _hold_for_new_shop(payment, session)
    await ledger.record(
        f"payment:{payment.id}",
        {
            ledger.provider_account(payment.provider): payment.amount,
            ledger.merchant_account(payment.merchant_id): payment.fee - payment.amount,
            ledger.FEES: -payment.fee,
        },
        session,
    )


def _tell(payment: Payment) -> None:
    """The team when it is paid, and the customer either way"""
    paid = payment.status == PaymentStatus.PAID
    news = [(Event.YOU_PAID if paid else Event.NOT_PAID, payment.id)]
    if paid:
        news.append((Event.PAYMENT_RECEIVED, payment.merchant_id))
    for event, to in news:
        notify(
            event,
            to,
            payment.id,
            payment.amount,
            simulated=payment.provider == SIMULATOR,
            payment_id=payment.id if event == Event.PAYMENT_RECEIVED else None,
        )


async def _hold_for_new_shop(payment: Payment, session: AsyncSession) -> None:
    """In the days after its first paid payment, which can be this one. Not once we have
    checked that it is a business"""
    if await is_checked_business(payment.merchant_id, session):
        return
    first_paid_at = (
        await session.exec(
            select(Payment.completed_at)
            .where(
                Payment.merchant_id == payment.merchant_id,
                Payment.status == PaymentStatus.PAID,
            )
            .order_by(MOMENT)
            .limit(1)
        )
    ).one()
    new_until = first_paid_at + timedelta(days=settings.HOLD_NEW_SHOP_DAYS)
    if payment.completed_at < new_until:
        payment.held = (payment.amount - payment.fee) * settings.HOLD_PERCENT // 100
    if payment.held:
        payment.held_until = payment.completed_at + timedelta(days=settings.HOLD_DAYS)


async def _report_paid_twice(payment: Payment, session: AsyncSession) -> None:
    """Possible when a provider confirms an attempt that it first said had failed"""
    other = (
        await session.exec(
            select(Payment.id).where(
                Payment.request_id == payment.request_id,
                Payment.id != payment.id,
                Payment.status == PaymentStatus.PAID,
            )
        )
    ).first()
    if other:
        # A person has to pay one of them back
        logger.error(f"Payments {other} and {payment.id} paid the same request")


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
                .values(next_check_at=next_check(created_at, now))
            )
        await session.commit()

    slots = asyncio.Semaphore(CHECKS_AT_ONCE)

    async def check(id: uuid.UUID, provider: str) -> None:
        async with slots:
            await check_payment(id, provider)

    await asyncio.gather(*(check(id, provider) for id, provider, _ in due))
    return len(due)


async def under_way(provider: str, session: AsyncSession) -> dict[uuid.UUID, datetime]:
    """Payments we wait to hear about, and when they began"""
    rows = await session.exec(
        select(Payment.id, Payment.created_at).where(
            Payment.provider == provider, Payment.status == PaymentStatus.PENDING
        )
    )
    return dict(rows.all())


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
    merchant_id: uuid.UUID,
    period: Period,
    day: date | None,
    month: date | None,
    session: AsyncSession,
) -> dict:
    """Everything on the shop's first page, for a period or for one day.

    A payment belongs to the day it was paid, not the day it was asked for.
    """
    now = utc_now()
    start, end = view_range(period, day, now)
    month_start, month_end = month_range(month or day or now.date())
    mine = Payment.merchant_id == merchant_id
    paid = Payment.status == PaymentStatus.PAID
    in_period = and_(mine, MOMENT >= start, MOMENT < end)
    latest_first = (MOMENT.desc(), col(Payment.id).desc())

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
    paid_on = cast(func.timezone("UTC", MOMENT), Date)
    first_paid_on = await session.exec(
        select(paid_on).where(mine, paid).order_by(MOMENT).limit(1)
    )
    days = await session.exec(
        select(paid_on, func.sum(Payment.amount))
        .where(mine, paid, MOMENT >= month_start, MOMENT < month_end)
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
        "first_paid_on": first_paid_on.first(),
        "today": now.date(),
        "month": month_start.date(),
        "days": [{"day": paid_day, "total": sales} for paid_day, sales in days],
    }


async def list_payments(
    merchant_id: uuid.UUID,
    limit: int,
    before: uuid.UUID | None,
    period: Period | None,
    status: PaymentStatus | None,
    session: AsyncSession,
    payout_id: uuid.UUID | None = None,
) -> tuple[list[Payment], uuid.UUID | None]:
    """Newest first. Also returns where the next page starts, if there is one.

    In the order they were started, which never changes, so nobody misses one or
    sees one twice while going through the pages.
    """
    newest_first = tuple_(col(Payment.created_at), col(Payment.id))
    query = select(Payment).where(Payment.merchant_id == merchant_id)
    if period:
        # The same payments as on the first page
        start, end = period_range(period, utc_now())
        query = query.where(MOMENT >= start, MOMENT < end)
    if status:
        query = query.where(Payment.status == status)
    if payout_id:
        query = query.where(Payment.payout_id == payout_id)
    if before:
        last = await get_payment(merchant_id, before, session)
        query = query.where(newest_first < tuple_(last.created_at, last.id))
    query = query.order_by(
        col(Payment.created_at).desc(), col(Payment.id).desc()
    ).limit(limit + 1)
    found = list((await session.exec(query)).all())
    page = found[:limit]
    return page, page[-1].id if len(found) > limit else None


def shops_by_reference(text: str) -> Select | None:
    """The ids of shops with a payment whose reference starts like this. From 8 letters,
    which people can read out, and None if it can't be a reference."""
    typed = text.lower().replace("-", "")
    if not re.fullmatch("[0-9a-f]{8,32}", typed):
        return None
    first, last = (uuid.UUID(typed.ljust(32, end)) for end in "0f")
    return select(Payment.merchant_id).where(col(Payment.id).between(first, last))


def not_for_payout(
    merchant_id: uuid.UUID, due: datetime, since: datetime | None = None
) -> ScalarSelect[int]:
    """The part of the balance that a payout at this moment leaves for later.

    That is the shop's share of payments no payout covers yet, or only of those since
    a moment, and what is still held of the others. Without what was refunded.
    """
    newer = and_(col(Payment.payout_id).is_(None), ~_OVERDRAWN)
    if since:
        newer = and_(newer, col(Payment.completed_at) >= since)
    share = Payment.amount - Payment.fee - Payment.refunded
    left = case((newer, share), else_=HELD)
    return (
        select(func.coalesce(func.sum(left), 0))
        .where(
            Payment.merchant_id == merchant_id,
            Payment.status == PaymentStatus.PAID,
            or_(newer, _still_held(due)),
        )
        .scalar_subquery()
    )


def _still_held(due: datetime) -> ColumnElement[bool]:
    return and_(
        Payment.held > 0,
        col(Payment.released_payout_id).is_(None),
        col(Payment.held_until) > due,
    )


async def held_until_mornings(
    merchant_id: uuid.UUID, due: datetime, session: AsyncSession
) -> list[tuple[date, int]]:
    """What is still held then, by the first day whose payout hour is not too early"""
    # Just before the payout hour is the same day, just after it is the next
    morning = (
        cast(
            func.timezone("UTC", col(Payment.held_until))
            - timedelta(hours=settings.PAYOUT_HOUR, microseconds=1),
            Date,
        )
        + 1
    )
    rows = await session.exec(
        select(morning, func.sum(HELD))
        .where(Payment.merchant_id == merchant_id, _still_held(due), HELD > 0)
        .group_by(morning)
        .order_by(morning)
    )
    return [(day, int(amount)) for day, amount in rows]


class Covered(NamedTuple):
    """Totals of what a payout covers, in pesewas"""

    sales: int  # what customers paid
    fees: int
    refunds: int  # that no earlier payout counted
    held_back: int  # of these payments, for later
    still_held: int  # of payments in earlier payouts


async def add_to_payout(
    merchant_id: uuid.UUID,
    payout_id: uuid.UUID,
    until: datetime,
    due: datetime,
    session: AsyncSession,
) -> Covered:
    """Mark the payments a payout covers, and the holds that are over when it goes out"""
    await session.exec(
        update(Payment)
        .where(
            col(Payment.merchant_id) == merchant_id,
            col(Payment.status) == PaymentStatus.PAID,
            col(Payment.payout_id).is_(None),
            or_(col(Payment.completed_at) < until, _OVERDRAWN),
        )
        .values(payout_id=payout_id)
        .execution_options(synchronize_session=False)
    )
    await session.exec(
        update(Payment)
        .where(
            col(Payment.merchant_id) == merchant_id,
            col(Payment.payout_id).is_not(None),
            Payment.held > 0,
            col(Payment.released_payout_id).is_(None),
            col(Payment.held_until) <= due,
        )
        .values(released_payout_id=payout_id)
        .execution_options(synchronize_session=False)
    )
    # A refund of a payment that still waits is counted together with that payment
    await session.exec(
        update(Refund)
        .where(
            col(Refund.merchant_id) == merchant_id,
            col(Refund.payout_id).is_(None),
            col(Refund.status) != RefundStatus.FAILED,
            col(Refund.payment_id) == Payment.id,
            col(Payment.payout_id).is_not(None),
        )
        .values(payout_id=payout_id)
        .execution_options(synchronize_session=False)
    )
    refunds = await session.exec(
        select(func.sum(Refund.amount)).where(Refund.payout_id == payout_id)
    )
    covered = Payment.payout_id == payout_id
    held = and_(Payment.held > 0, col(Payment.released_payout_id).is_(None))
    sales, fees, held_back, still_held = (
        await session.exec(
            select(
                func.sum(Payment.amount).filter(covered),
                func.sum(Payment.fee).filter(covered),
                func.sum(HELD).filter(covered, held),
                func.sum(HELD).filter(Payment.payout_id != payout_id, held),
            ).where(Payment.merchant_id == merchant_id, or_(covered, held))
        )
    ).one()
    return Covered(
        sales=int(sales or 0),
        fees=int(fees or 0),
        refunds=int(refunds.one() or 0),
        held_back=int(held_back or 0),
        still_held=int(still_held or 0),
    )
