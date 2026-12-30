"""Giving a customer their money back, to the wallet or card they paid with.

A refund is its own record. The payment stays paid and only counts how much of it
was refunded, so sales and limits don't change.
"""

import asyncio
import uuid
from datetime import date, datetime, timedelta

from sqlalchemy import and_, exists, func, or_, tuple_
from sqlalchemy.orm import aliased
from sqlmodel import col, select, update
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.app.auth.models import utc_now
from backend.app.core.config import settings
from backend.app.core.db import async_session
from backend.app.core.errors import api_error
from backend.app.core.logging import get_logger
from backend.app.core.money import cedis
from backend.app.ledger import service as ledger
from backend.app.merchants.service import lock_merchant
from backend.app.notifications import service as notifications
from backend.app.notifications.service import Event, notify, record_news
from backend.app.payments.models import (
    Payment,
    PaymentStatus,
    Refund,
    RefundFailure,
    RefundStatus,
)
from backend.app.payments.periods import Period, view_range
from backend.app.payments.providers import (
    NOT_SENT_AFTER,
    ProviderUnavailable,
    RefundResult,
    RefundState,
    get_provider,
    next_check,
)
from backend.app.payments.schema import FailedRefund
from backend.app.payments.service import (
    CHECK_BATCH,
    CHECKS_AT_ONCE,
    PROVIDER_TIMEOUT_SECONDS,
    get_payment,
)
from backend.app.payments.simulator import SIMULATOR

logger = get_logger()

REFUND_DAYS = 90
# How long, and how many, Home tells about
TELL_FAILED_DAYS = 7
TELL_FAILED = 3
SMALLEST_REFUND = 100  # pesewas, or what is left if that is less


def _too_late(payment: Payment) -> bool:
    return (
        payment.completed_at is None
        or utc_now() - payment.completed_at >= timedelta(days=REFUND_DAYS)
    )


def refundable(payment: Payment) -> int:
    """The most that can still be refunded, if the shop's balance allows it"""
    if payment.status != PaymentStatus.PAID or _too_late(payment):
        return 0
    return payment.amount - payment.refunded


def can_change(payment: Payment, made: list[Refund]) -> bool:
    """Whether the customer can still hear something new about it"""
    return (
        payment.status == PaymentStatus.PENDING
        or refundable(payment) > 0
        or any(r.status == RefundStatus.SENDING for r in made)
    )


async def forget_followers() -> None:
    """Of payments that nothing more will happen to: see can_change"""
    now = utc_now()
    # The last message may still be on its way, and money can arrive after a failure
    a_day_ago = now - timedelta(days=1)
    finished = select(Payment.id).where(
        or_(
            and_(
                Payment.status == PaymentStatus.FAILED,
                col(Payment.completed_at) < a_day_ago,
            ),
            and_(
                Payment.status == PaymentStatus.PAID,
                or_(
                    col(Payment.completed_at) <= now - timedelta(days=REFUND_DAYS),
                    Payment.refunded == Payment.amount,
                ),
            ),
        ),
        ~exists().where(
            col(Refund.payment_id) == col(Payment.id),
            or_(
                col(Refund.status) == RefundStatus.SENDING,
                col(Refund.completed_at) > a_day_ago,
            ),
        ),
    )
    async with async_session() as session:
        await notifications.forget_followers(finished, session)


def _check_amount(payment: Payment, amount: int) -> None:
    if payment.status != PaymentStatus.PAID:
        raise api_error(409, "Only a paid payment can be refunded")
    if payment.refunded == payment.amount:
        raise api_error(409, "This payment was already refunded in full")
    if _too_late(payment):
        raise api_error(
            409, f"A payment can be refunded for {REFUND_DAYS} days, and those are over"
        )
    left = refundable(payment)
    if amount > left:
        raise api_error(422, f"You can refund up to {cedis(left)} of this payment")
    smallest = min(SMALLEST_REFUND, left)
    if amount < smallest:
        raise api_error(422, f"The smallest refund is {cedis(smallest)}")


async def create(
    merchant_id: uuid.UUID,
    payment_id: uuid.UUID,
    amount: int,
    idempotency_key: str,
    made_by: uuid.UUID,
    session: AsyncSession,
) -> Refund:
    """Take the money out of the balance and send it. Repeating returns the first one."""
    if settings.ENVIRONMENT == "production":
        # Only the simulator exists, and it must never look like real money
        raise api_error(503, "Refunds are not switched on yet")
    # Payouts and other refunds wait, so the same money is never spent twice
    await lock_merchant(merchant_id, session)
    payment = await get_payment(merchant_id, payment_id, session)
    existing = (
        await session.exec(
            select(Refund).where(
                Refund.merchant_id == merchant_id,
                Refund.idempotency_key == idempotency_key,
            )
        )
    ).first()
    if existing:
        if (existing.payment_id, existing.amount) != (payment_id, amount):
            raise api_error(
                409,
                "This request was already used for a different refund",
                "Start the refund again",
            )
        return existing

    _check_amount(payment, amount)
    balance = await ledger.merchant_balance(merchant_id, session)
    if amount > balance:
        raise api_error(
            409,
            "Your balance is too low for this refund",
            f"You can refund up to {cedis(balance)} now",
        )

    now = utc_now()
    refund = Refund(
        merchant_id=merchant_id,
        payment_id=payment_id,
        made_by=made_by,
        idempotency_key=idempotency_key,
        amount=amount,
        provider=payment.provider,
        created_at=now,
        next_check_at=next_check(now, now),
    )
    session.add(refund)
    payment.refunded += amount
    await ledger.record(
        f"refund:{refund.id}",
        {ledger.merchant_account(merchant_id): amount, ledger.IN_TRANSIT: -amount},
        session,
    )
    # Before the provider is asked, so no refund can exist without a record
    await session.commit()
    logger.info(f"Refund {refund.id} of payment {payment_id} made by {made_by}")

    try:
        async with asyncio.timeout(PROVIDER_TIMEOUT_SECONDS):
            result = await get_provider(refund.provider).refund(
                refund.id, payment_id, amount
            )
        await apply_result(refund.id, result)
    except (ProviderUnavailable, TimeoutError):
        # It may have been refunded. The regular checks will find out
        logger.warning(f"No answer when sending refund {refund.id}")
    except Exception as e:
        # The refund is saved, so an error here would invite a second one
        logger.opt(exception=e).error(f"Could not send refund {refund.id}")
    await session.refresh(refund)
    return refund


async def apply_result(refund_id: uuid.UUID, result: RefundResult) -> None:
    """Save what the provider said. Safe to repeat, in any order and at once."""
    now = utc_now()
    async with async_session() as session:
        merchant_id = (
            await session.exec(select(Refund.merchant_id).where(Refund.id == refund_id))
        ).one()
        # As when it was made, so a payout never sees half of it
        await lock_merchant(merchant_id, session)
        refund = await session.get_one(Refund, refund_id)
        said = {
            RefundState.REFUNDED: RefundStatus.REFUNDED,
            RefundState.FAILED: RefundStatus.FAILED,
        }.get(result.state)

        if refund.status != RefundStatus.SENDING:
            if said and said != refund.status:
                # A person has to look at this. Moving money now could pay twice
                logger.error(
                    f"{refund.provider} now says {said.value} for refund {refund.id}, "
                    f"which we have as {refund.status.value}"
                )
            return
        if said == RefundStatus.REFUNDED:
            if result.amount != refund.amount:
                # Left as it is on purpose: a person has to look at this
                logger.error(
                    f"Refund {refund.id} is for {refund.amount} pesewas, "
                    f"but {refund.provider} gave back {result.amount}"
                )
                return
            refund.status = RefundStatus.REFUNDED
            goes_to = ledger.provider_account(refund.provider)
        elif said == RefundStatus.FAILED or (
            result.state == RefundState.UNKNOWN
            and now - refund.created_at > NOT_SENT_AFTER
        ):
            refund.status = RefundStatus.FAILED
            refund.failure_reason = (
                result.reason or RefundFailure.PROVIDER
                if said
                else RefundFailure.NOT_SENT
            )
            goes_to = ledger.merchant_account(merchant_id)
            payment = await session.get_one(Payment, refund.payment_id)
            payment.refunded -= refund.amount
        else:
            return

        refund.completed_at = now
        await ledger.record(
            f"refund:{refund.id}:{refund.status.value}",
            {ledger.IN_TRANSIT: refund.amount, goes_to: -refund.amount},
            session,
        )
        if refund.status == RefundStatus.FAILED:
            await record_news(
                Event.REFUND_FAILED,
                merchant_id,
                refund_id,
                refund.amount,
                session,
                simulated=refund.provider == SIMULATOR,
                payment_id=refund.payment_id,
            )
        await session.commit()
    event, to = (
        (Event.REFUND_FAILED, merchant_id)
        if refund.status == RefundStatus.FAILED
        else (Event.YOU_GOT_BACK, refund.payment_id)
    )
    notify(
        event,
        to,
        refund_id,
        refund.amount,
        simulated=refund.provider == SIMULATOR,
        payment_id=refund.payment_id if event == Event.REFUND_FAILED else None,
    )


async def _check(refund_id: uuid.UUID, provider: str) -> None:
    """Ask the provider once and save the answer. Never raises."""
    try:
        async with asyncio.timeout(PROVIDER_TIMEOUT_SECONDS):
            result = await get_provider(provider).check_refund(refund_id)
        await apply_result(refund_id, result)
    except (ProviderUnavailable, TimeoutError):
        logger.warning(f"No answer when checking refund {refund_id}")
    except Exception as e:
        # One broken refund must not hold up the others
        logger.opt(exception=e).error(f"Could not check refund {refund_id}")


async def check_sent_refunds() -> int:
    """Ask the provider about refunds that are due a check. Returns how many."""
    now = utc_now()
    async with async_session() as session:
        due = (
            await session.exec(
                select(Refund.id, Refund.provider, Refund.created_at)
                .where(
                    Refund.status == RefundStatus.SENDING, Refund.next_check_at <= now
                )
                .order_by(col(Refund.next_check_at))
                .limit(CHECK_BATCH)
                .with_for_update(skip_locked=True)
            )
        ).all()
        for id, _, created_at in due:
            await session.exec(
                update(Refund)
                .where(col(Refund.id) == id)
                .values(next_check_at=next_check(created_at, now))
            )
        await session.commit()

    slots = asyncio.Semaphore(CHECKS_AT_ONCE)

    async def check(id: uuid.UUID, provider: str) -> None:
        async with slots:
            await _check(id, provider)

    await asyncio.gather(*(check(id, provider) for id, provider, _ in due))
    return len(due)


async def under_way(provider: str, session: AsyncSession) -> dict[uuid.UUID, datetime]:
    """Refunds we wait to hear about, and when they began"""
    rows = await session.exec(
        select(Refund.id, Refund.created_at).where(
            Refund.provider == provider, Refund.status == RefundStatus.SENDING
        )
    )
    return dict(rows.all())


async def list_refunds(payment_id: uuid.UUID, session: AsyncSession) -> list[Refund]:
    """Newest first"""
    refunds = await session.exec(
        select(Refund)
        .where(Refund.payment_id == payment_id)
        .order_by(col(Refund.created_at).desc(), col(Refund.id).desc())
    )
    return list(refunds.all())


async def list_for_shop(
    merchant_id: uuid.UUID, limit: int, before: uuid.UUID | None, session: AsyncSession
) -> tuple[list[tuple[Refund, Payment]], uuid.UUID | None]:
    """Newest first, with their payments, and where the next page starts if any"""
    query = (
        select(Refund, Payment)
        .join(Payment, col(Payment.id) == col(Refund.payment_id))
        .where(Refund.merchant_id == merchant_id)
    )
    if before:
        last = await session.get(Refund, before)
        if last is None or last.merchant_id != merchant_id:
            raise api_error(404, "Refund not found")
        query = query.where(
            tuple_(col(Refund.created_at), col(Refund.id))
            < tuple_(last.created_at, last.id)
        )
    query = query.order_by(col(Refund.created_at).desc(), col(Refund.id).desc())
    found = list((await session.exec(query.limit(limit + 1))).all())
    page = found[:limit]
    return page, page[-1][0].id if len(found) > limit else None


async def on_home(
    merchant_id: uuid.UUID,
    period: Period,
    day: date | None,
    with_failures: bool,
    session: AsyncSession,
) -> dict:
    """Refunds for the shop's first page, on the day they were made"""
    now = utc_now()
    start, end = view_range(period, day, now)
    total, count = (
        await session.exec(
            select(func.coalesce(func.sum(Refund.amount), 0), func.count()).where(
                Refund.merchant_id == merchant_id,
                Refund.status != RefundStatus.FAILED,
                Refund.created_at >= start,
                Refund.created_at < end,
            )
        )
    ).one()
    return {
        "refunded": int(total),
        "refund_count": count,
        "failed_refunds": await _failed(merchant_id, now, session)
        if with_failures
        else [],
    }


async def _failed(
    merchant_id: uuid.UUID, now: datetime, session: AsyncSession
) -> list[FailedRefund]:
    """The latest ones, until someone tries again or a week has passed"""
    newer = aliased(Refund)
    rows = await session.exec(
        select(Refund, Payment)
        .join(Payment, col(Payment.id) == col(Refund.payment_id))
        .where(
            Refund.merchant_id == merchant_id,
            Refund.status == RefundStatus.FAILED,
            col(Refund.completed_at) > now - timedelta(days=TELL_FAILED_DAYS),
            ~exists().where(
                newer.payment_id == Refund.payment_id,
                newer.created_at > Refund.completed_at,
            ),
        )
        .order_by(col(Refund.completed_at).desc(), col(Refund.id))
        .limit(TELL_FAILED)
    )
    return [
        FailedRefund(
            id=refund.id,
            payment_id=payment.id,
            amount=refund.amount,
            payment_amount=payment.amount,
            failure_reason=refund.failure_reason,
            customer_phone=payment.customer_phone,
            card_brand=payment.card_brand,
            card_last4=payment.card_last4,
        )
        for refund, payment in rows
    ]
