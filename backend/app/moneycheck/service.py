"""Each day: do providers hold the money that our ledger says they hold?

It only reports. A person has to find out what happened, so nothing is corrected here
and payouts go on.
"""

import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlmodel import select

from backend.app.auth.models import utc_now
from backend.app.core.background import Lock, only_one
from backend.app.core.config import settings
from backend.app.core.db import async_session
from backend.app.core.logging import get_logger
from backend.app.core.money import cedis
from backend.app.ledger import service as ledger
from backend.app.moneycheck.models import MoneyCheck
from backend.app.payments import providers as payment_providers
from backend.app.payments import refunds
from backend.app.payments import service as payments
from backend.app.payments.providers import ProviderUnavailable
from backend.app.payouts import payday
from backend.app.payouts import providers as payout_providers

logger = get_logger()

PROVIDER_TIMEOUT_SECONDS = 30
# Every provider has answered long before this
LATE_AFTER = timedelta(days=1)


@dataclass(frozen=True)
class Comparison:
    """In pesewas, both without what is under way"""

    provider: str
    at: datetime
    held: int
    recorded: int
    under_way: int  # how many payments, refunds and payouts
    late: int  # how many of those for more than a day

    @property
    def difference(self) -> int:
        return self.held - self.recorded

    def __str__(self) -> str:
        if not self.difference:
            return f"{self.provider} holds what it should, {cedis(self.held)}"
        word = "more" if self.difference > 0 else "less"
        return (
            f"{self.provider} holds {cedis(abs(self.difference))} {word} than our "
            f"ledger says: {cedis(self.held)}, not {cedis(self.recorded)}"
        )


async def providers() -> list[str]:
    async with async_session() as session:
        return sorted({*await ledger.providers(session), *payment_providers.PROVIDERS})


async def compare(provider: str) -> Comparison | None:
    """None when the provider gives no answer"""
    # Both sides as they were at this moment, so what happens during the check is in
    # neither of them
    now = utc_now()
    async with async_session() as session:
        # All of our side from one moment too: a payment can't be under way in one
        # query and recorded in the next
        await session.connection(
            execution_options={"isolation_level": "REPEATABLE READ"}
        )
        under_way = {
            **await payments.under_way(provider, session),
            **await refunds.under_way(provider, session),
            **await payday.under_way(provider, session),
        }
        recorded, recorded_later = await ledger.held_by(provider, now, session)
    leaving_out = under_way.keys() | recorded_later
    try:
        async with asyncio.timeout(PROVIDER_TIMEOUT_SECONDS):
            held = await payment_providers.get_provider(provider).moved(
                now, leaving_out
            ) + await payout_providers.get_provider(provider).moved(now, leaving_out)
    except (ProviderUnavailable, TimeoutError):
        logger.warning(f"{provider} did not say how much money it holds")
        return None
    except Exception as e:
        logger.opt(exception=e).error(f"Could not check the money at {provider}")
        return None
    return Comparison(
        provider=provider,
        at=now,
        held=held,
        recorded=recorded,
        under_way=len(under_way),
        late=sum(created_at < now - LATE_AFTER for created_at in under_way.values()),
    )


async def check_if_due() -> int:
    """Check each provider once a day, also after a late start. Returns how many."""
    now = utc_now()
    if now.hour < settings.MONEY_CHECK_HOUR:
        return 0
    checked = 0
    async with only_one(Lock.CHECK_MONEY) as free, async_session() as session:
        if not free:
            return 0
        done = await session.exec(
            select(MoneyCheck.provider).where(MoneyCheck.day == now.date())
        )
        for provider in set(await providers()) - set(done.all()):
            found = await compare(provider)
            if found is None:
                continue  # the next round asks again
            if found.difference:
                logger.error(f"Money check: {found}")
            if found.late:
                logger.warning(
                    f"Money check: {found.late} payments, refunds or payouts at "
                    f"{provider} have been under way for more than a day"
                )
            session.add(
                MoneyCheck(
                    day=now.date(),
                    provider=provider,
                    checked_at=found.at,
                    held=found.held,
                    recorded=found.recorded,
                )
            )
            await session.commit()
            checked += 1
    return checked
