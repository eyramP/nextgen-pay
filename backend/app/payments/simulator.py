"""Stands in for the mobile money networks. No real money moves.

It keeps its own table, as an outside company would. The last four digits of the
phone number decide what the customer does; every other number pays.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import BigInteger
from sqlalchemy.dialects import postgresql as pg
from sqlalchemy.dialects.postgresql import insert
from sqlmodel import Column, Field, SQLModel

from backend.app.auth.models import utc_now
from backend.app.core.db import async_session
from backend.app.payments.models import Channel, FailureReason
from backend.app.payments.providers import (
    ChargeResult,
    ChargeStatus,
    ProviderUnavailable,
)

SIMULATOR = "simulator"


@dataclass(frozen=True)
class Behaviour:
    seconds: int = 4  # until the customer answers
    failure: FailureReason | None = None
    reply_lost: bool = False  # the customer is asked, but we never hear back
    never_arrives: bool = False


PAYS = Behaviour()
BEHAVIOURS = {
    "0001": Behaviour(failure=FailureReason.DECLINED),
    "0002": Behaviour(failure=FailureReason.INSUFFICIENT_FUNDS),
    "0003": Behaviour(seconds=120, failure=FailureReason.NO_ANSWER),
    "0004": Behaviour(seconds=60),
    "0005": Behaviour(reply_lost=True),
    "0006": Behaviour(never_arrives=True),
}


class SimulatorCharge(SQLModel, table=True):
    reference: uuid.UUID = Field(primary_key=True)
    amount: int = Field(sa_type=BigInteger)
    failure: FailureReason | None = Field(default=None)
    answered_at: datetime = Field(
        sa_column=Column(pg.TIMESTAMP(timezone=True), nullable=False)
    )


class Simulator:
    async def charge(
        self, reference: uuid.UUID, amount: int, channel: Channel, phone: str
    ) -> ChargeResult:
        behaviour = BEHAVIOURS.get(phone[-4:], PAYS)
        if behaviour.never_arrives:
            raise ProviderUnavailable("Simulated: the request was lost")
        async with async_session() as session:
            await session.exec(
                insert(SimulatorCharge)
                .values(
                    reference=reference,
                    amount=amount,
                    failure=behaviour.failure,
                    answered_at=utc_now() + timedelta(seconds=behaviour.seconds),
                )
                .on_conflict_do_nothing()
            )
            await session.commit()
        if behaviour.reply_lost:
            raise ProviderUnavailable("Simulated: the reply was lost")
        return ChargeResult(ChargeStatus.PENDING)

    async def check(self, reference: uuid.UUID) -> ChargeResult:
        async with async_session() as session:
            charge = await session.get(SimulatorCharge, reference)
        if charge is None:
            return ChargeResult(ChargeStatus.UNKNOWN)
        if utc_now() < charge.answered_at:
            return ChargeResult(ChargeStatus.PENDING)
        if charge.failure:
            return ChargeResult(ChargeStatus.FAILED, reason=charge.failure)
        return ChargeResult(ChargeStatus.PAID, amount=charge.amount)
