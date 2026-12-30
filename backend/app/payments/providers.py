"""What every payment provider must be able to do"""

import uuid
from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum
from typing import Protocol

from backend.app.payments.models import Channel, FailureReason, RefundFailure

# Something the provider still does not know after this long never reached it.
# Must be well over the time we wait for an answer
NOT_SENT_AFTER = timedelta(minutes=1)


def next_check(created_at: datetime, now: datetime) -> datetime:
    """Often at first, then less, but never giving up"""
    age = now - created_at
    if age < timedelta(minutes=5):
        return now + timedelta(seconds=5)
    if age < timedelta(hours=1):
        return now + timedelta(minutes=1)
    return now + timedelta(minutes=10)


class ProviderUnavailable(Exception):
    """No clear answer. The customer may still have paid, so never treat it as a failure."""


class ChargeStatus(str, Enum):
    PENDING = "pending"
    PAID = "paid"
    FAILED = "failed"
    UNKNOWN = "unknown"  # the provider has never heard of this payment


@dataclass(frozen=True)
class Card:
    """Never the whole number: that stays with the provider"""

    brand: str
    last4: str


@dataclass(frozen=True)
class ChargeResult:
    status: ChargeStatus
    amount: int = 0
    reason: FailureReason | None = None
    card: Card | None = None


class RefundState(str, Enum):
    PENDING = "pending"
    REFUNDED = "refunded"
    FAILED = "failed"
    UNKNOWN = "unknown"  # the provider has never heard of this refund


@dataclass(frozen=True)
class RefundResult:
    state: RefundState
    amount: int = 0
    reason: RefundFailure | None = None


class PaymentProvider(Protocol):
    async def charge(
        self, reference: uuid.UUID, amount: int, channel: Channel, phone: str | None
    ) -> ChargeResult:
        """Ask the customer to approve. The same reference never charges twice.

        There is a phone for every channel except cards.
        """

    async def check(self, reference: uuid.UUID) -> ChargeResult:
        """Where the payment stands now"""

    async def refund(
        self, reference: uuid.UUID, payment: uuid.UUID, amount: int
    ) -> RefundResult:
        """Give back part of a payment, to the wallet or card it came from.

        The same reference never refunds twice.
        """

    async def check_refund(self, reference: uuid.UUID) -> RefundResult:
        """Where the refund stands now"""

    async def moved(self, until: datetime, leaving_out: Collection[uuid.UUID]) -> int:
        """Pesewas from customers, less refunds, that it finished up to a moment.

        For the daily check: without the payments and refunds we leave out.
        """


# Those that can hold our money
PROVIDERS = ["simulator"]


def get_provider(name: str) -> PaymentProvider:
    from backend.app.payments.simulator import SIMULATOR, Simulator

    if name == SIMULATOR:
        return Simulator()
    raise LookupError(f"No payment provider named {name}")
