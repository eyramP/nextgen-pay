"""Telling the owner that our staff changed something about their shop"""

import uuid
from collections.abc import Callable

from sqlmodel.ext.asyncio.session import AsyncSession

from backend.app.core.logging import get_logger
from backend.app.merchants.models import Merchant
from backend.app.merchants.service import owner_emails
from backend.app.notifications.service import Event, notify, record_news

logger = get_logger()


async def save_and_tell_owner(
    shop: Merchant, event: Event, email: Callable[[str], None], session: AsyncSession
) -> None:
    """Commits, and what goes wrong afterwards never raises. Email sends one to an
    address"""
    about = uuid.uuid4()
    await record_news(event, shop.id, about, 0, session, simulated=False)
    await session.commit()
    notify(event, shop.id, about, simulated=False)
    try:
        for address in await owner_emails(shop.id, session):
            email(address)
    except Exception as e:
        # Only the kind of error, because the rest can hold their email
        logger.error(f"No email of {event.value} {shop.id}: {type(e).__name__}")
