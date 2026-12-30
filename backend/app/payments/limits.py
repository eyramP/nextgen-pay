from sqlalchemy import and_, func
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.app.auth.models import utc_now
from backend.app.core.errors import api_error
from backend.app.core.money import cedis
from backend.app.merchants.models import Merchant, Paused
from backend.app.payments.models import Payment, PaymentStatus


class OverLimit(Exception):
    """The merchant cannot take this payment. The text is for the merchant only."""

    def __init__(self, message: str, action: str) -> None:
        super().__init__(message)
        self.message = message
        self.action = action


def check_not_paused(merchant: Merchant, by_customer: bool = False) -> None:
    """Needs the merchant locked"""
    if merchant.paused == Paused.ALL:
        raise api_error(
            409,
            "This shop can't take payments right now",
            "Please ask the shop" if by_customer else "The owner can read more on Home",
        )


def check_amount(merchant: Merchant, amount: int) -> None:
    if amount > merchant.payment_limit:
        raise OverLimit(
            f"One payment can be up to {cedis(merchant.payment_limit)}",
            "Enter a smaller amount",
        )


async def check_limits(
    merchant: Merchant, amount: int, visitor: str | None, session: AsyncSession
) -> None:
    """Needs the merchant locked, so payments made at once cannot pass together"""
    check_amount(merchant, amount)
    # Ghana keeps UTC all year, so this is midnight there
    midnight = utc_now().replace(hour=0, minute=0, second=0, microsecond=0)
    unpaid_by_visitor = and_(
        Payment.status == PaymentStatus.PENDING, Payment.visitor == visitor
    )
    result = await session.exec(
        select(
            func.coalesce(func.sum(Payment.amount), 0),
            func.coalesce(func.sum(Payment.amount).filter(unpaid_by_visitor), 0),
        ).where(
            Payment.merchant_id == merchant.id,
            Payment.created_at >= midnight,
            Payment.status != PaymentStatus.FAILED,
        )
    )
    today, unpaid = map(int, result.one())
    left = max(merchant.daily_limit - today, 0)
    if amount > left:
        raise OverLimit(
            f"You can take {cedis(left)} more today",
            f"Your daily limit is {cedis(merchant.daily_limit)}",
        )
    # Unpaid attempts hold part of the daily limit, so nobody may hold all of it
    if visitor and unpaid + amount > merchant.daily_limit // 2:
        raise OverLimit("This customer has too much waiting", "Finish those first")
