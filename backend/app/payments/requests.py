"""Asking for an exact amount, which can be paid once.

Each attempt to pay is an ordinary payment that points to its request. Whether the
request is paid follows from those, so the two can never disagree.
"""

import uuid
from datetime import timedelta

from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.app.auth.models import utc_now
from backend.app.core.errors import api_error
from backend.app.merchants.service import lock_merchant, random_code
from backend.app.payments.limits import check_amount, check_not_paused
from backend.app.payments.models import (
    AmountRequest,
    Payment,
    PaymentStatus,
    RequestStatus,
)

LASTS = timedelta(hours=24)
# Longer than a shop's code, because it also tells what someone is buying
CODE_LENGTH = 12


async def _find(
    session: AsyncSession, *where, limit: int | None = None
) -> list[tuple[AmountRequest, RequestStatus, bool]]:
    """Newest first, with the status and whether someone is paying it now"""
    found = (
        await session.exec(
            select(AmountRequest)
            .where(*where)
            .order_by(
                col(AmountRequest.created_at).desc(), col(AmountRequest.id).desc()
            )
            .limit(limit)
            .execution_options(populate_existing=True)
        )
    ).all()
    # Its own query: as part of the one above, Postgres reads every payment there is
    rows = await session.exec(
        select(Payment.request_id, Payment.status).where(
            col(Payment.request_id).in_([r.id for r in found]),
            Payment.status != PaymentStatus.FAILED,
        )
    )
    payments = set(rows.all())
    now = utc_now()

    def status(request: AmountRequest, paid: bool, paying: bool) -> RequestStatus:
        if paid:
            return RequestStatus.PAID
        if request.cancelled_at:
            return RequestStatus.CANCELLED
        # A payment that started in time may still arrive
        if request.expires_at <= now and not paying:
            return RequestStatus.EXPIRED
        return RequestStatus.WAITING

    result = []
    for request in found:
        paid = (request.id, PaymentStatus.PAID) in payments
        paying = (request.id, PaymentStatus.PENDING) in payments
        result.append((request, status(request, paid, paying), paying))
    return result


async def create(
    merchant_id: uuid.UUID,
    amount: int,
    note: str,
    created_by: uuid.UUID,
    session: AsyncSession,
) -> tuple[AmountRequest, RequestStatus]:
    merchant = await lock_merchant(merchant_id, session)
    check_not_paused(merchant)
    check_amount(merchant, amount)
    now = utc_now()
    request = AmountRequest(
        merchant_id=merchant_id,
        created_by=created_by,
        code=random_code(CODE_LENGTH),
        amount=amount,
        note=note,
        created_at=now,
        expires_at=now + LASTS,
    )
    session.add(request)
    await session.commit()
    return request, RequestStatus.WAITING


async def latest(
    merchant_id: uuid.UUID, limit: int, session: AsyncSession
) -> tuple[list[tuple[AmountRequest, RequestStatus]], bool]:
    """Also returns whether there are more"""
    found = await _find(
        session, AmountRequest.merchant_id == merchant_id, limit=limit + 1
    )
    return [(r, status) for r, status, _ in found[:limit]], len(found) > limit


async def get_by_code(
    code: str, session: AsyncSession
) -> tuple[AmountRequest, RequestStatus]:
    found = await _find(session, AmountRequest.code == code)
    if not found:
        raise api_error(
            404, "We can't find this request", "Check the link or scan again"
        )
    request, status, _ = found[0]
    return request, status


async def cancel(
    merchant_id: uuid.UUID, request_id: uuid.UUID, session: AsyncSession
) -> tuple[AmountRequest, RequestStatus]:
    # Payments start under the same lock, so nobody can begin to pay meanwhile
    await lock_merchant(merchant_id, session)
    found = await _find(
        session,
        AmountRequest.id == request_id,
        AmountRequest.merchant_id == merchant_id,
    )
    if not found:
        raise api_error(404, "Request not found")
    request, status, paying = found[0]
    if status == RequestStatus.PAID:
        raise api_error(409, "This request is already paid")
    if paying:
        raise api_error(
            409, "A customer is paying this right now", "Try again in a moment"
        )
    if status == RequestStatus.WAITING:
        request.cancelled_at = utc_now()
        status = RequestStatus.CANCELLED
    await session.commit()
    return request, status


async def check_open(request_id: uuid.UUID, session: AsyncSession) -> None:
    """Refuse a new attempt when it can't be paid. Needs the merchant locked."""
    _, status, paying = (await _find(session, AmountRequest.id == request_id))[0]
    if status == RequestStatus.PAID:
        # Perhaps by this same person, so don't say whether they were charged
        raise api_error(409, "This request is already paid", "Nobody can pay it again")
    if status == RequestStatus.CANCELLED:
        raise api_error(410, "The shop cancelled this request", "Ask for a new one")
    if status == RequestStatus.EXPIRED:
        raise api_error(410, "This request has expired", "Ask the shop for a new one")
    if paying:
        raise api_error(
            409, "Someone is already paying this", "Wait a moment, then try again"
        )
