"""Pausing a shop: only its payouts, or its payouts and new payments.

What was already started goes on, and refunds stay possible. Everything here needs the
shop locked, so a pause can't cross with a payout or a payment that is starting.
"""

from sqlmodel.ext.asyncio.session import AsyncSession

from backend.app.auth.models import utc_now
from backend.app.core.config import settings
from backend.app.core.emails import messages
from backend.app.core.errors import api_error
from backend.app.merchants import telling
from backend.app.merchants.deps import allows
from backend.app.merchants.models import Merchant, MerchantMember, Paused
from backend.app.merchants.permissions import Permission
from backend.app.merchants.schema import PauseView
from backend.app.notifications.service import Event

_ORDER = [Paused.NOTHING, Paused.PAYOUTS, Paused.ALL]


def pause(
    shop: Merchant,
    level: Paused,
    reason: str,
    about_fraud: bool,
    by_check: bool = False,
) -> None:
    """Also to go from payouts only to everything. The way back needs a second
    person, or an admin"""
    if _ORDER.index(level) <= _ORDER.index(shop.paused):
        raise api_error(409, "This shop is already paused", "Reload the page to see it")
    shop.paused = level
    shop.paused_at = utc_now()
    shop.pause_reason = reason
    shop.pause_about_fraud = about_fraud
    shop.pause_by_check = by_check


def let_continue(shop: Merchant) -> None:
    shop.paused = Paused.NOTHING
    shop.paused_at = shop.pause_reason = None
    shop.pause_about_fraud = shop.pause_by_check = False


async def save_and_tell_owner(shop: Merchant, session: AsyncSession) -> None:
    """After either of the two. Commits, and what goes wrong afterwards never raises"""

    def email(address: str) -> None:
        if shop.paused == Paused.NOTHING:
            messages.send_shop_continues_email(address, shop.business_name)
        else:
            messages.send_shop_paused_email(
                address,
                shop.business_name,
                payments_too=shop.paused == Paused.ALL,
                reason=_reason_for_owner(shop),
            )

    event = Event.SHOP_CONTINUES if shop.paused == Paused.NOTHING else Event.SHOP_PAUSED
    await telling.save_and_tell_owner(shop, event, email, session)


def _reason_for_owner(shop: Merchant) -> str | None:
    return None if shop.pause_about_fraud else shop.pause_reason


def shown_to(member: MerchantMember, shop: Merchant) -> PauseView | None:
    if shop.paused == Paused.NOTHING or shop.paused_at is None:
        return None
    if shop.paused == Paused.PAYOUTS and not allows(member, Permission.VIEW_BALANCE):
        return None  # it changes nothing for them, and is about money they don't see
    is_owner = allows(member, Permission.MANAGE_PAYOUTS)
    return PauseView(
        level=shop.paused,
        reason=_reason_for_owner(shop) if is_owner else None,
        at=shop.paused_at,
        support_email=settings.SUPPORT_EMAIL,
    )
