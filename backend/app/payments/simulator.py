"""Stands in for the mobile money networks. No real money moves.

It keeps its own table, as an outside company would. The last four digits of the
phone number can decide what the customer does. For every other number the customer
answers on the simulated phone that the checkout shows, and for a card on the
simulated card company's page. There are only test cards, and nowhere to type one.
The last two digits of a refund's amount can decide what happens to the refund.
"""

import uuid
from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum
from typing import Literal

from sqlalchemy import BigInteger, func
from sqlalchemy.dialects import postgresql as pg
from sqlalchemy.dialects.postgresql import insert
from sqlmodel import Column, Field, SQLModel, col, select, update

from backend.app.auth.models import utc_now
from backend.app.core.db import async_session
from backend.app.payments.models import Channel, FailureReason, RefundFailure
from backend.app.payments.providers import (
    Card,
    ChargeResult,
    ChargeStatus,
    ProviderUnavailable,
    RefundResult,
    RefundState,
)

SIMULATOR = "simulator"
PROMPT_SECONDS = 120


@dataclass(frozen=True)
class Behaviour:
    seconds: int = 4  # until the customer answers
    failure: FailureReason | None = None
    reply_lost: bool = False  # the customer is asked, but we never hear back
    never_arrives: bool = False
    by_hand: bool = False  # waits for the simulated phone


BY_HAND = Behaviour(PROMPT_SECONDS, FailureReason.NO_ANSWER, by_hand=True)
BEHAVIOURS = {
    "0000": Behaviour(),
    "0001": Behaviour(failure=FailureReason.DECLINED),
    "0002": Behaviour(failure=FailureReason.INSUFFICIENT_FUNDS),
    "0003": Behaviour(PROMPT_SECONDS, FailureReason.NO_ANSWER),
    "0004": Behaviour(seconds=60),
    "0005": Behaviour(reply_lost=True),
    "0006": Behaviour(never_arrives=True),
}


class TestCard(str, Enum):
    """By their last four digits"""

    VISA = "4242"
    MASTERCARD = "4444"
    DECLINED = "0002"
    EMPTY = "9995"


# The brand, and why it fails if it does
CARDS: dict[TestCard, tuple[str, FailureReason | None]] = {
    TestCard.VISA: ("visa", None),
    TestCard.MASTERCARD: ("mastercard", None),
    TestCard.DECLINED: ("visa", FailureReason.DECLINED),
    TestCard.EMPTY: ("mastercard", FailureReason.INSUFFICIENT_FUNDS),
}


@dataclass(frozen=True)
class RefundBehaviour:
    seconds: int = 4  # until it has arrived
    failure: RefundFailure | None = None
    reply_lost: bool = False  # it is refunded, but we never hear back
    never_arrives: bool = False
    never_answers: bool = False


# By the pesewas, like GHS 5.91
REFUNDS = {
    91: RefundBehaviour(failure=RefundFailure.ACCOUNT),
    92: RefundBehaviour(failure=RefundFailure.PROVIDER),
    94: RefundBehaviour(seconds=60),
    95: RefundBehaviour(reply_lost=True),
    96: RefundBehaviour(never_arrives=True),
    97: RefundBehaviour(never_answers=True),
}


class SimulatorRefund(SQLModel, table=True):
    reference: uuid.UUID = Field(primary_key=True)
    charge: uuid.UUID
    amount: int = Field(sa_type=BigInteger)
    failure: RefundFailure | None = Field(default=None)
    # Empty when it never answers
    answered_at: datetime | None = Field(
        default=None, sa_column=Column(pg.TIMESTAMP(timezone=True))
    )


class SimulatorCharge(SQLModel, table=True):
    reference: uuid.UUID = Field(primary_key=True)
    amount: int = Field(sa_type=BigInteger)
    failure: FailureReason | None = Field(default=None)
    answered_at: datetime = Field(
        sa_column=Column(pg.TIMESTAMP(timezone=True), nullable=False)
    )
    # Waiting for someone to tap Approve or Decline, or to choose a card
    by_hand: bool = Field(default=False)
    card: bool = Field(default=False)
    card_brand: str | None = Field(default=None, max_length=20)
    card_last4: str | None = Field(default=None, max_length=4)


class Simulator:
    async def charge(
        self, reference: uuid.UUID, amount: int, channel: Channel, phone: str | None
    ) -> ChargeResult:
        behaviour = BEHAVIOURS.get(phone[-4:], BY_HAND) if phone else BY_HAND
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
                    by_hand=behaviour.by_hand,
                    card=channel == Channel.CARD,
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
        card = (
            Card(charge.card_brand, charge.card_last4)
            if charge.card_brand and charge.card_last4
            else None
        )
        if charge.failure:
            return ChargeResult(ChargeStatus.FAILED, reason=charge.failure, card=card)
        return ChargeResult(ChargeStatus.PAID, amount=charge.amount, card=card)

    async def refund(
        self, reference: uuid.UUID, payment: uuid.UUID, amount: int
    ) -> RefundResult:
        behaviour = REFUNDS.get(amount % 100, RefundBehaviour())
        if behaviour.never_arrives:
            raise ProviderUnavailable("Simulated: the request was lost")
        async with async_session() as session:
            await session.exec(
                insert(SimulatorRefund)
                .values(
                    reference=reference,
                    charge=payment,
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
        return RefundResult(RefundState.PENDING)

    async def check_refund(self, reference: uuid.UUID) -> RefundResult:
        async with async_session() as session:
            refund = await session.get(SimulatorRefund, reference)
        if refund is None:
            return RefundResult(RefundState.UNKNOWN)
        if refund.answered_at is None or utc_now() < refund.answered_at:
            return RefundResult(RefundState.PENDING)
        if refund.failure:
            return RefundResult(RefundState.FAILED, reason=refund.failure)
        return RefundResult(RefundState.REFUNDED, amount=refund.amount)

    async def moved(self, until: datetime, leaving_out: Collection[uuid.UUID]) -> int:
        async with async_session() as session:
            charged, refunded = [
                int(
                    (
                        await session.exec(
                            select(func.coalesce(func.sum(table.amount), 0)).where(
                                col(table.failure).is_(None),
                                table.answered_at <= until,
                                col(table.reference).not_in(leaving_out),
                            )
                        )
                    ).one()
                )
                for table in (SimulatorCharge, SimulatorRefund)
            ]
        return charged - refunded


async def waiting_for(reference: uuid.UUID) -> Literal["phone", "card"] | None:
    """What the customer has to do now, if anything"""
    async with async_session() as session:
        charge = await session.get(SimulatorCharge, reference)
    if not charge or not charge.by_hand or utc_now() >= charge.answered_at:
        return None
    return "card" if charge.card else "phone"


async def answer(reference: uuid.UUID, approve: bool) -> None:
    """The tap on the simulated phone. Only the first one counts."""
    await _finish(reference, False, None if approve else FailureReason.DECLINED)


async def choose_card(reference: uuid.UUID, card: TestCard | None) -> None:
    """On the simulated card company's page. Only the first choice counts."""
    if card is None:
        await _finish(reference, True, FailureReason.CANCELLED)
        return
    brand, failure = CARDS[card]
    await _finish(reference, True, failure, card_brand=brand, card_last4=card.value)


async def _finish(
    reference: uuid.UUID, by_card: bool, failure: FailureReason | None, **details: str
) -> None:
    now = utc_now()
    async with async_session() as session:
        await session.exec(
            update(SimulatorCharge)
            .where(
                col(SimulatorCharge.reference) == reference,
                col(SimulatorCharge.card).is_(by_card),
                col(SimulatorCharge.by_hand).is_(True),
                col(SimulatorCharge.answered_at) > now,
            )
            .values(by_hand=False, answered_at=now, failure=failure, **details)
        )
        await session.commit()
