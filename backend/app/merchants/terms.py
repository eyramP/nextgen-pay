"""What a shop pays us, and how much it can take.

Everything here needs the shop locked, so a change can't cross with a payment that is
starting. A payment keeps the fee it started with.
"""

from dataclasses import dataclass

from sqlmodel.ext.asyncio.session import AsyncSession

from backend.app.core.emails import messages
from backend.app.core.errors import api_error
from backend.app.core.money import cedis, percent
from backend.app.merchants.models import Merchant
from backend.app.merchants.telling import save_and_tell_owner
from backend.app.notifications.service import Event

HIGHEST_FEE_BPS = 500
# Pesewas
LOWEST_LIMIT = 1_00
HIGHEST_LIMIT = 5_000_000_00


@dataclass(frozen=True)
class Limits:
    payment_limit: int
    daily_limit: int

    @classmethod
    def of(cls, shop: Merchant) -> "Limits":
        return cls(shop.payment_limit, shop.daily_limit)

    def is_higher_than(self, other: "Limits") -> bool:
        """In any part"""
        return (
            self.payment_limit > other.payment_limit
            or self.daily_limit > other.daily_limit
        )

    def changes_from(self, old: "Limits") -> list[tuple[str, str, str]]:
        """Only what is different: its name, and both amounts"""
        both = (
            ("One payment", old.payment_limit, self.payment_limit),
            ("a day", old.daily_limit, self.daily_limit),
        )
        return [(name, cedis(a), cedis(b)) for name, a, b in both if a != b]

    def in_log(self, old: "Limits") -> str:
        """How they changed, for the log of our staff"""
        return ", ".join(f"{name} {a} to {b}" for name, a, b in self.changes_from(old))


def check_fee(fee_bps: int) -> None:
    if not 0 <= fee_bps <= HIGHEST_FEE_BPS:
        raise api_error(400, f"A fee can be from 0% to {percent(HIGHEST_FEE_BPS)}")


def check_limits(new: Limits) -> None:
    if new.payment_limit < LOWEST_LIMIT or new.daily_limit > HIGHEST_LIMIT:
        raise api_error(
            400,
            f"Limits can be from {cedis(LOWEST_LIMIT)} to {cedis(HIGHEST_LIMIT)}",
        )
    if new.daily_limit < new.payment_limit:
        raise api_error(
            400, "The limit for a day can't be lower than the one for a payment"
        )


async def save_fee(shop: Merchant, fee_bps: int, session: AsyncSession) -> None:
    """Commits, and tells the owner"""
    lines = [
        f"Our fee was {percent(shop.fee_bps)} of each payment, and is now "
        f"{percent(fee_bps)}.",
        "It counts for payments that start from now on. The fee of earlier payments "
        "stays the same.",
    ]
    shop.fee_bps = fee_bps
    await _save(shop, Event.FEE_CHANGED, "Your fee has changed", lines, session)


async def save_limits(shop: Merchant, new: Limits, session: AsyncSession) -> None:
    """Commits, and tells the owner"""
    old = Limits.of(shop)
    lines = []
    if new.payment_limit != old.payment_limit:
        lines.append(
            f"One payment could be up to {cedis(old.payment_limit)}, and can now be up "
            f"to {cedis(new.payment_limit)}."
        )
    if new.daily_limit != old.daily_limit:
        lines.append(
            f"In one day you could take up to {cedis(old.daily_limit)}, and can now "
            f"take up to {cedis(new.daily_limit)}."
        )
    shop.payment_limit, shop.daily_limit = new.payment_limit, new.daily_limit
    await _save(shop, Event.LIMITS_CHANGED, "Your limits have changed", lines, session)


async def _save(
    shop: Merchant, event: Event, title: str, lines: list[str], session: AsyncSession
) -> None:
    def email(address: str) -> None:
        messages.send_terms_changed_email(address, shop.business_name, title, lines)

    await save_and_tell_owner(shop, event, email, session)
