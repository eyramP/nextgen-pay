"""Paying shops: what is ready, sending it, and finding out how it ended"""

import asyncio
import uuid
from datetime import date, datetime, timedelta

from sqlalchemy import func, tuple_
from sqlmodel import col, select, update
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.app.auth.models import utc_now
from backend.app.core.background import Lock, only_one
from backend.app.core.config import settings
from backend.app.core.db import async_session
from backend.app.core.errors import api_error
from backend.app.core.logging import get_logger
from backend.app.ledger import service as ledger
from backend.app.merchants.models import Paused
from backend.app.merchants.service import get_merchant, lock_merchant
from backend.app.notifications.service import Event, notify, record_news
from backend.app.payments import service as payments
from backend.app.payments.periods import day_range
from backend.app.payments.providers import NOT_SENT_AFTER, next_check
from backend.app.payouts.models import (
    Payday,
    Payout,
    PayoutAccount,
    PayoutFailure,
    PayoutStatus,
)
from backend.app.payouts.news import email_owner
from backend.app.payouts.providers import (
    PayoutResult,
    PayoutState,
    ProviderUnavailable,
    get_provider,
)
from backend.app.payouts.schema import FailedPayout, Hold, NextPayout, Release
from backend.app.payouts.service import get_accounts
from backend.app.payouts.simulator import SIMULATOR
from backend.app.payouts.workdays import (
    first_workday,
    holidays_since,
    knows_holidays_of,
    workday,
)

logger = get_logger()

PROVIDER_TIMEOUT_SECONDS = 10
SHOPS_AT_ONCE = 5
CHECK_BATCH = 50

NEWEST_FIRST = (col(Payout.created_at).desc(), col(Payout.id).desc())


async def pay_if_due() -> int:
    """Pay every shop, once each working day. Safe to run at any time and at once.

    After a late start it still pays that day. Returns how many payouts it started.
    """
    now = utc_now()
    today = now.date()
    if settings.ENVIRONMENT == "production" or now.hour < settings.PAYOUT_HOUR:
        # In production there is only the simulator, which pays nobody
        return 0
    async with only_one(Lock.PAY_SHOPS) as free, async_session() as session:
        if not free or await session.get(Payday, today):
            return 0
        if await first_workday(today, session) != today:
            return 0
        started, all_done = await _pay_shops(
            today, day_range(today)[0], payout_time(today)
        )
        if all_done:
            session.add(Payday(day=today))
            if today.month == 12 and not await knows_holidays_of(
                today.year + 1, session
            ):
                logger.error(
                    f"Add the public holidays of {today.year + 1}, or payouts will go "
                    "out on them. Finance does this under Money"
                )
        await session.commit()
    return len(started)


async def pay_now() -> list[Payout]:
    """For demos: as if the next payout morning had come. Returns the payouts."""
    if settings.ENVIRONMENT == "production":
        raise RuntimeError("Not in production")
    async with async_session() as session:
        day = await _next_payday(session)
    started, _ = await _pay_shops(None, utc_now(), payout_time(day))
    return started


def payout_time(day: date) -> datetime:
    return day_range(day)[0] + timedelta(hours=settings.PAYOUT_HOUR)


async def _next_payday(session: AsyncSession) -> date:
    today = utc_now().date()
    day = await first_workday(today, session)
    if day == today and await session.get(Payday, today):
        day = await first_workday(today + timedelta(days=1), session)
    return day


async def _pay_shops(
    payday: date | None, until: datetime, due: datetime
) -> tuple[list[Payout], bool]:
    """Covers payments until a moment, and releases holds that are over when it is due.

    Returns the payouts it started, and whether every shop had its turn"""
    async with async_session() as session:
        shops = (
            await session.exec(
                select(PayoutAccount.merchant_id)
                .where(
                    col(PayoutAccount.confirmed_at).is_not(None),
                    col(PayoutAccount.ended_at).is_(None),
                )
                .distinct()
            )
        ).all()
    slots = asyncio.Semaphore(SHOPS_AT_ONCE)
    payouts: list[Payout] = []

    async def pay(merchant_id: uuid.UUID) -> bool:
        async with slots:
            try:
                started = await _start(merchant_id, payday, until, due)
                if started:
                    payout, account = started
                    payouts.append(payout)
                    if payout.status == PayoutStatus.WAITING:
                        tell(payout, Event.PAYOUT_WAITING)
                        await email_owner(payout.id)
                    else:
                        await send(payout, account)
                return True
            except Exception as e:
                # One broken shop must not hold up the others
                logger.opt(exception=e).error(f"Could not pay merchant {merchant_id}")
                return False

    return payouts, all(await asyncio.gather(*map(pay, shops)))


async def _start(
    merchant_id: uuid.UUID, payday: date | None, until: datetime, due: datetime
) -> tuple[Payout, PayoutAccount] | None:
    async with async_session() as session:
        started = await take_out(merchant_id, payday, until, due, session)
        if started:
            # Before the provider is asked, so no payout can exist without a record
            await session.commit()
        return started


async def take_out(
    merchant_id: uuid.UUID,
    payday: date | None,
    until: datetime,
    due: datetime,
    session: AsyncSession,
    at: datetime | None = None,
) -> tuple[Payout, PayoutAccount] | None:
    """Take what is ready out of the balance, if it is enough.

    The caller commits it, but nothing at all when there is no payout. It starts now,
    unless a demo says when.
    """
    shop = await lock_merchant(merchant_id, session)
    if shop.paused != Paused.NOTHING:
        return None  # its money stays in the balance for a later payout
    account, _ = await get_accounts(merchant_id, session, at=due)
    if account is None or account.stopped_at:
        return None
    if await ledger.merchant_balance(merchant_id, session) < settings.SMALLEST_PAYOUT:
        return None
    if (
        payday
        and (
            await session.exec(
                select(Payout.id).where(
                    Payout.merchant_id == merchant_id, Payout.payday == payday
                )
            )
        ).first()
    ):
        return None

    id = uuid.uuid4()
    covered = await payments.add_to_payout(merchant_id, id, until, due, session)
    # A refund can lower an earlier hold, and one that failed raises it again
    freed = await _held_by_payouts(merchant_id, session) - covered.still_held
    released = max(freed, 0)
    held_back = covered.held_back + max(-freed, 0)
    # The rest of the balance is newer payments and what is held.
    # Read together, so one that is paid at this moment is in both or in neither
    balance, for_later = (
        await session.exec(
            select(
                ledger.balance_of(merchant_id),
                payments.not_for_payout(merchant_id, due),
            )
        )
    ).one()
    amount = int(balance) - int(for_later)
    if amount < settings.SMALLEST_PAYOUT:
        return None  # nothing is saved, so its payments wait too

    # Not when the run began: a long run would make this look old, and the checks
    # would give the money back while it is still being sent
    now = at or utc_now()
    waits = amount > settings.CHECK_PAYOUTS_ABOVE
    payout = Payout(
        id=id,
        merchant_id=merchant_id,
        account_id=account.id,
        payday=payday,
        amount=amount,
        sales=covered.sales,
        fees=covered.fees,
        refunds=covered.refunds,
        held_back=held_back,
        released=released,
        left_over=amount
        - (covered.sales - covered.fees - covered.refunds - held_back + released),
        status=PayoutStatus.WAITING if waits else PayoutStatus.SENDING,
        provider=account.provider,
        created_at=now,
        sent_at=None if waits else now,
        next_check_at=next_check(now, now),
    )
    session.add(payout)
    await ledger.record(
        f"payout:{id}",
        {
            ledger.merchant_account(merchant_id): amount,
            ledger.IN_TRANSIT: -amount,
        },
        session,
    )
    if waits:
        await record(payout, Event.PAYOUT_WAITING, session)
    return payout, account


async def _held_by_payouts(merchant_id: uuid.UUID, session: AsyncSession) -> int:
    """What all payouts so far held back and did not release"""
    held = await session.exec(
        select(func.coalesce(func.sum(Payout.held_back - Payout.released), 0)).where(
            Payout.merchant_id == merchant_id
        )
    )
    return int(held.one())


async def send(payout: Payout, account: PayoutAccount) -> None:
    try:
        async with asyncio.timeout(PROVIDER_TIMEOUT_SECONDS):
            result = await get_provider(payout.provider).send(
                payout.id, payout.amount, account.institution, account.number
            )
    except (ProviderUnavailable, TimeoutError):
        # It may have been paid. The regular checks will find out
        logger.warning(f"No answer when sending payout {payout.id}")
    except Exception as e:
        logger.opt(exception=e).error(f"Could not send payout {payout.id}")
    else:
        await apply_result(payout.id, result)


async def apply_result(payout_id: uuid.UUID, result: PayoutResult) -> None:
    """Save what the provider said. Safe to repeat, in any order and at once."""
    now = utc_now()
    async with async_session() as session:
        payout = (
            await session.exec(
                select(Payout).where(Payout.id == payout_id).with_for_update()
            )
        ).one()
        said = {
            PayoutState.PAID: PayoutStatus.PAID,
            PayoutState.FAILED: PayoutStatus.FAILED,
        }.get(result.state)

        if payout.status != PayoutStatus.SENDING:
            if said and said != payout.status:
                # A person has to look at this. Moving money now could pay twice
                logger.error(
                    f"{payout.provider} now says {said.value} for payout {payout.id}, "
                    f"which we have as {payout.status.value}"
                )
            return
        if said == PayoutStatus.PAID:
            if result.amount != payout.amount:
                # Left as it is on purpose: a person has to look at this
                logger.error(
                    f"Payout {payout.id} is for {payout.amount} pesewas, "
                    f"but {payout.provider} paid {result.amount}"
                )
                return
            payout.status = PayoutStatus.PAID
            goes_to = ledger.provider_account(payout.provider)
        elif said == PayoutStatus.FAILED:
            payout.failure_reason = result.reason or PayoutFailure.PROVIDER
        elif (
            result.state == PayoutState.UNKNOWN
            and payout.sent_at
            and now - payout.sent_at > NOT_SENT_AFTER
        ):
            payout.failure_reason = PayoutFailure.NOT_SENT
        else:
            return
        if payout.failure_reason:
            payout.status = PayoutStatus.FAILED
            goes_to = ledger.merchant_account(payout.merchant_id)
        if payout.failure_reason == PayoutFailure.ACCOUNT:
            # Until the owner confirms it again. It would only fail every day
            await session.exec(
                update(PayoutAccount)
                .where(col(PayoutAccount.id) == payout.account_id)
                .values(stopped_at=now)
            )

        payout.completed_at = now
        await ledger.record(
            f"payout:{payout.id}:{payout.status.value}",
            {ledger.IN_TRANSIT: payout.amount, goes_to: -payout.amount},
            session,
        )
        failed = payout.status == PayoutStatus.FAILED
        event = Event.PAYOUT_FAILED if failed else Event.PAYOUT_SENT
        await record(payout, event, session)
        await session.commit()
        if failed:
            due = payout_time(await _next_payday(session))
            account, _ = await get_accounts(payout.merchant_id, session, at=due)
            changed = account is not None and account.id != payout.account_id
    tell(payout, event)
    if failed:
        await email_owner(payout_id, account if changed else None)


async def record(payout: Payout, event: Event, session: AsyncSession) -> None:
    await record_news(
        event,
        payout.merchant_id,
        payout.id,
        payout.amount,
        session,
        simulated=payout.provider == SIMULATOR,
    )


def tell(payout: Payout, event: Event) -> None:
    notify(
        event,
        payout.merchant_id,
        payout.id,
        payout.amount,
        simulated=payout.provider == SIMULATOR,
    )


async def _check(payout_id: uuid.UUID, provider: str) -> None:
    """Ask the provider once and save the answer. Never raises."""
    try:
        async with asyncio.timeout(PROVIDER_TIMEOUT_SECONDS):
            result = await get_provider(provider).check(payout_id)
        await apply_result(payout_id, result)
    except (ProviderUnavailable, TimeoutError):
        logger.warning(f"No answer when checking payout {payout_id}")
    except Exception as e:
        # One broken payout must not hold up the others
        logger.opt(exception=e).error(f"Could not check payout {payout_id}")


async def check_sent_payouts() -> int:
    """Ask the provider about payouts that are due a check. Returns how many."""
    now = utc_now()
    async with async_session() as session:
        due = (
            await session.exec(
                select(Payout.id, Payout.provider, Payout.sent_at)
                .where(
                    Payout.status == PayoutStatus.SENDING, Payout.next_check_at <= now
                )
                .order_by(col(Payout.next_check_at))
                .limit(CHECK_BATCH)
                .with_for_update(skip_locked=True)
            )
        ).all()
        for id, _, sent_at in due:
            await session.exec(
                update(Payout)
                .where(col(Payout.id) == id)
                .values(next_check_at=next_check(sent_at, now))
            )
        await session.commit()

    slots = asyncio.Semaphore(SHOPS_AT_ONCE)

    async def check(id: uuid.UUID, provider: str) -> None:
        async with slots:
            await _check(id, provider)

    await asyncio.gather(*(check(id, provider) for id, provider, _ in due))
    return len(due)


async def under_way(provider: str, session: AsyncSession) -> dict[uuid.UUID, datetime]:
    """Payouts we wait to hear about, and when they were sent"""
    rows = await session.exec(
        select(Payout.id, Payout.sent_at).where(
            Payout.provider == provider, Payout.status == PayoutStatus.SENDING
        )
    )
    return dict(rows.all())


async def next_payout(merchant_id: uuid.UUID, session: AsyncSession) -> NextPayout:
    """The next payday, and what would go out if no more money came in"""
    day = await _next_payday(session)
    due = payout_time(day)
    balance, for_later = (
        await session.exec(
            select(
                ledger.balance_of(merchant_id),
                payments.not_for_payout(merchant_id, due, since=day_range(day)[0]),
            )
        )
    ).one()
    account, _ = await get_accounts(merchant_id, session, at=due)
    latest = (
        await session.exec(
            select(Payout)
            .where(Payout.merchant_id == merchant_id)
            .order_by(*NEWEST_FIRST)
            .limit(1)
        )
    ).first()
    waiting = await session.exec(
        select(func.coalesce(func.sum(Payout.amount), 0)).where(
            Payout.merchant_id == merchant_id, Payout.status == PayoutStatus.WAITING
        )
    )
    shop = await get_merchant(merchant_id, session)
    state = "stopped" if account and account.stopped_at else "ready"
    return NextPayout(
        day=day,
        # Refunds can use what is held or arrived today too
        amount=max(int(balance) - int(for_later), 0),
        smallest=settings.SMALLEST_PAYOUT,
        account=state if account else "none",
        paused=shop.paused != Paused.NOTHING,
        failed=FailedPayout(amount=latest.amount, reason=latest.failure_reason)
        if latest and latest.failure_reason
        else None,
        hold=await _hold(merchant_id, due, int(balance), session),
        waiting=int(waiting.one()),
    )


async def _hold(
    merchant_id: uuid.UUID, due: datetime, balance: int, session: AsyncSession
) -> Hold:
    """Never more than the balance, because refunds can use what is held"""
    holidays = await holidays_since(due.date(), session)
    releases: dict[date, int] = {}
    mornings = await payments.held_until_mornings(merchant_id, due, session)
    # The first release gets smaller, because what is held longer stays held
    for morning, held in reversed(mornings):
        if amount := min(held, balance):
            day = workday(morning, holidays)
            releases[day] = releases.get(day, 0) + amount
            balance -= amount
    return Hold(
        amount=sum(releases.values()),
        releases=[
            Release(day=day, amount=part) for day, part in sorted(releases.items())
        ],
        percent=settings.HOLD_PERCENT,
        days=settings.HOLD_DAYS,
        new_shop_days=settings.HOLD_NEW_SHOP_DAYS,
    )


async def get_payout(
    merchant_id: uuid.UUID, payout_id: uuid.UUID, session: AsyncSession
) -> Payout:
    payout = (
        await session.exec(
            select(Payout).where(
                Payout.id == payout_id, Payout.merchant_id == merchant_id
            )
        )
    ).first()
    if payout is None:
        raise api_error(404, "Payout not found")
    return payout


async def list_payouts(
    merchant_id: uuid.UUID, limit: int, before: uuid.UUID | None, session: AsyncSession
) -> tuple[list[tuple[Payout, PayoutAccount]], uuid.UUID | None]:
    """Newest first, with their accounts, and where the next page starts if any"""
    query = (
        select(Payout, PayoutAccount)
        .join(PayoutAccount, col(PayoutAccount.id) == col(Payout.account_id))
        .where(Payout.merchant_id == merchant_id)
    )
    if before:
        last = await get_payout(merchant_id, before, session)
        query = query.where(
            tuple_(col(Payout.created_at), col(Payout.id))
            < tuple_(last.created_at, last.id)
        )
    query = query.order_by(*NEWEST_FIRST).limit(limit + 1)
    found = list((await session.exec(query)).all())
    page = found[:limit]
    return page, page[-1][0].id if len(found) > limit else None
