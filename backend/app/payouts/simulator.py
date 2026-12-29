"""Stands in for the companies that pay out. No real money moves, nobody is looked up.

It keeps its own table, as an outside company would. The last four digits of the
account can decide what happens. Every other number has a made-up holder, always the
same one, and is paid within a few seconds.
"""

import uuid
import zlib
from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import BigInteger, func
from sqlalchemy.dialects import postgresql as pg
from sqlalchemy.dialects.postgresql import insert
from sqlmodel import Column, Field, SQLModel, col, select

from backend.app.auth.models import utc_now
from backend.app.core.db import async_session
from backend.app.payouts.models import PayoutFailure
from backend.app.payouts.providers import (
    PayoutResult,
    PayoutState,
    ProviderUnavailable,
)

SIMULATOR = "simulator"
NO_ACCOUNT = "0009"

NAMES = [
    "Abena Owusu",
    "Akosua Mensah",
    "Esi Appiah",
    "Kojo Asante",
    "Kwabena Boateng",
    "Kwame Osei",
    "Yaa Amoako",
    "Yaw Darko",
]


@dataclass(frozen=True)
class Behaviour:
    seconds: int = 4  # until it has arrived
    failure: PayoutFailure | None = None
    reply_lost: bool = False  # it is paid, but we never hear back
    never_arrives: bool = False
    never_answers: bool = False


BEHAVIOURS = {
    "0001": Behaviour(failure=PayoutFailure.ACCOUNT),
    "0002": Behaviour(failure=PayoutFailure.PROVIDER),
    "0004": Behaviour(seconds=60),
    "0005": Behaviour(reply_lost=True),
    "0006": Behaviour(never_arrives=True),
    "0007": Behaviour(never_answers=True),
}


class SimulatorPayout(SQLModel, table=True):
    reference: uuid.UUID = Field(primary_key=True)
    amount: int = Field(sa_type=BigInteger)
    failure: PayoutFailure | None = Field(default=None)
    # Empty when it never answers
    answered_at: datetime | None = Field(
        default=None, sa_column=Column(pg.TIMESTAMP(timezone=True))
    )


class SimulatedPayouts:
    async def holder(self, institution: str, number: str) -> str | None:
        if number.endswith(NO_ACCOUNT):
            return None
        return NAMES[zlib.crc32(f"{institution}{number}".encode()) % len(NAMES)]

    async def send(
        self, reference: uuid.UUID, amount: int, institution: str, number: str
    ) -> PayoutResult:
        behaviour = BEHAVIOURS.get(number[-4:], Behaviour())
        if behaviour.never_arrives:
            raise ProviderUnavailable("Simulated: the request was lost")
        async with async_session() as session:
            await session.exec(
                insert(SimulatorPayout)
                .values(
                    reference=reference,
                    amount=amount,
                    failure=behaviour.failure,
                    answered_at=None
                    if behaviour.never_answers
                    else utc_now() + timedelta(seconds=behaviour.seconds),
                )
                .on_conflict_do_nothing()
            )
            await session.commit()
        if behaviour.reply_lost:
            raise ProviderUnavailable("Simulated: the reply was lost")
        return PayoutResult(PayoutState.PENDING)

    async def check(self, reference: uuid.UUID) -> PayoutResult:
        async with async_session() as session:
            payout = await session.get(SimulatorPayout, reference)
        if payout is None:
            return PayoutResult(PayoutState.UNKNOWN)
        if payout.answered_at is None or utc_now() < payout.answered_at:
            return PayoutResult(PayoutState.PENDING)
        if payout.failure:
            return PayoutResult(PayoutState.FAILED, reason=payout.failure)
        return PayoutResult(PayoutState.PAID, amount=payout.amount)

    async def moved(self, until: datetime, leaving_out: Collection[uuid.UUID]) -> int:
        async with async_session() as session:
            paid = await session.exec(
                select(func.coalesce(func.sum(SimulatorPayout.amount), 0)).where(
                    col(SimulatorPayout.failure).is_(None),
                    SimulatorPayout.answered_at <= until,
                    col(SimulatorPayout.reference).not_in(leaving_out),
                )
            )
        return -int(paid.one())
