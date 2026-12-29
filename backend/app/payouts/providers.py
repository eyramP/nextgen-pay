"""What a provider must be able to do to pay shops"""

from typing import Protocol


class ProviderUnavailable(Exception):
    """No clear answer"""


class PayoutProvider(Protocol):
    async def holder(self, institution: str, number: str) -> str | None:
        """The name on the account, or None when there is no such account"""


def get_provider(name: str) -> PayoutProvider:
    from backend.app.payouts.simulator import SIMULATOR, SimulatedPayouts

    if name == SIMULATOR:
        return SimulatedPayouts()
    raise LookupError(f"No payout provider named {name}")
