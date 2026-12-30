"""What a provider must be able to do to pay shops"""

import uuid
from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Protocol

from backend.app.payments.providers import ProviderUnavailable
from backend.app.payouts.models import PayoutFailure

__all__ = ["PayoutProvider", "PayoutResult", "PayoutState", "ProviderUnavailable"]


class PayoutState(str, Enum):
    PENDING = "pending"
    PAID = "paid"
    FAILED = "failed"
    UNKNOWN = "unknown"  # the provider has never heard of this payout


@dataclass(frozen=True)
class PayoutResult:
    state: PayoutState
    amount: int = 0
    reason: PayoutFailure | None = None


class PayoutProvider(Protocol):
    async def holder(self, institution: str, number: str) -> str | None:
        """The name on the account, or None when there is no such account"""

    async def send(
        self, reference: uuid.UUID, amount: int, institution: str, number: str
    ) -> PayoutResult:
        """Pay this account. The same reference never pays twice."""

    async def check(self, reference: uuid.UUID) -> PayoutResult:
        """Where the payout stands now"""

    async def moved(self, until: datetime, leaving_out: Collection[uuid.UUID]) -> int:
        """Pesewas of payouts that it finished up to a moment, below zero.

        For the daily check: without the payouts we leave out.
        """


def get_provider(name: str) -> PayoutProvider:
    from backend.app.payouts.simulator import SIMULATOR, SimulatedPayouts

    if name == SIMULATOR:
        return SimulatedPayouts()
    raise LookupError(f"No payout provider named {name}")
