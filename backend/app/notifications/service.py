"""Telling a shop's team, or a customer, what happened: on the devices where they asked
for it, and for the team also in the app (see news.py).

A message to a device comes on top of the app and the emails. One that isn't sent changes
nothing else, so sending never raises after money has moved.
"""

import uuid
from dataclasses import dataclass
from enum import Enum

from sqlalchemy import Select, exists
from sqlalchemy.dialects.postgresql import insert
from sqlmodel import col, delete, select
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.app.auth.models import AccountStatus, User, UserSession, utc_now
from backend.app.core.config import settings
from backend.app.core.db import async_session
from backend.app.core.errors import api_error
from backend.app.core.logging import get_logger
from backend.app.core.money import cedis
from backend.app.merchants.models import MerchantMember, MerchantRole
from backend.app.merchants.permissions import ROLE_PERMISSIONS, Permission
from backend.app.notifications import firebase
from backend.app.notifications.models import (
    Device,
    Follower,
    Kind,
    NewsItem,
    SwitchedOff,
)

logger = get_logger()

DEVICES_PER_PERSON = 10
DEVICES_PER_PAYMENT = 5

# Who hears about each kind, in the order of the page: those who may do this
AUDIENCE = {
    Kind.PAYMENT_RECEIVED: Permission.REQUEST_PAYMENT,
    Kind.PAYOUT_SENT: Permission.VIEW_BALANCE,
    Kind.PAYOUT_PROBLEM: Permission.MANAGE_PAYOUTS,
    Kind.REFUND_FAILED: Permission.REFUND,
    Kind.ACCOUNT_CHANGED: Permission.MANAGE_PAYOUTS,
    Kind.SHOP_PAUSED: Permission.MANAGE_PAYOUTS,
    Kind.TERMS_CHANGED: Permission.MANAGE_PAYOUTS,
    Kind.BUSINESS_CHECKED: Permission.SEND_PAPERS,
}
# Someone else can be in their account, they can't work until they act, they pay
# something else from now on, or it is the answer to what they sent
ALWAYS_ON = {
    Kind.ACCOUNT_CHANGED,
    Kind.SHOP_PAUSED,
    Kind.TERMS_CHANGED,
    Kind.BUSINESS_CHECKED,
}


class Event(str, Enum):
    PAYMENT_RECEIVED = "payment_received"
    PAYOUT_SENT = "payout_sent"
    PAYOUT_FAILED = "payout_failed"
    PAYOUT_WAITING = "payout_waiting"
    PAYOUT_REFUSED = "payout_refused"
    ACCOUNT_CHANGED = "account_changed"
    REFUND_FAILED = "refund_failed"
    SHOP_PAUSED = "shop_paused"
    SHOP_CONTINUES = "shop_continues"
    FEE_CHANGED = "fee_changed"
    LIMITS_CHANGED = "limits_changed"
    BUSINESS_APPROVED = "business_approved"
    BUSINESS_REFUSED = "business_refused"
    # For the customer
    YOU_PAID = "you_paid"
    NOT_PAID = "not_paid"
    YOU_GOT_BACK = "you_got_back"


@dataclass(frozen=True)
class News:
    kind: Kind | None  # None for the customer
    title: str
    body: str
    path: str


# Shown on locked screens, so without names, phone numbers, cards or accounts
NEWS = {
    Event.PAYMENT_RECEIVED: News(
        Kind.PAYMENT_RECEIVED, "{amount} received", "", "/dashboard/payments"
    ),
    Event.PAYOUT_SENT: News(
        Kind.PAYOUT_SENT, "Payout of {amount} sent", "", "/dashboard/payouts"
    ),
    Event.PAYOUT_FAILED: News(
        Kind.PAYOUT_PROBLEM,
        "Your payout of {amount} failed",
        "The money is back in your balance.",
        "/dashboard/payouts",
    ),
    Event.PAYOUT_WAITING: News(
        Kind.PAYOUT_PROBLEM,
        "Your payout of {amount} waits for a check",
        "We check large payouts before we send them.",
        "/dashboard/payouts",
    ),
    Event.PAYOUT_REFUSED: News(
        Kind.PAYOUT_PROBLEM,
        "Your payout of {amount} wasn't sent",
        "The money is back in your balance, and your payouts are paused.",
        "/dashboard/payouts",
    ),
    Event.ACCOUNT_CHANGED: News(
        Kind.ACCOUNT_CHANGED,
        "Your payout account was changed",
        "If this wasn't you, cancel it now.",
        "/dashboard/payouts",
    ),
    Event.REFUND_FAILED: News(
        Kind.REFUND_FAILED,
        "A refund of {amount} failed",
        "The money is back in your balance.",
        "/dashboard/payments",
    ),
    Event.SHOP_PAUSED: News(
        Kind.SHOP_PAUSED, "Your shop is paused", "Open Home to read more.", "/dashboard"
    ),
    Event.SHOP_CONTINUES: News(
        Kind.SHOP_PAUSED,
        "Your shop can continue",
        "It is no longer paused.",
        "/dashboard",
    ),
    Event.FEE_CHANGED: News(
        Kind.TERMS_CHANGED,
        "Your fee has changed",
        "Read the details in our email.",
        "/dashboard",
    ),
    Event.LIMITS_CHANGED: News(
        Kind.TERMS_CHANGED,
        "Your limits have changed",
        "Read the details in our email.",
        "/dashboard",
    ),
    Event.BUSINESS_APPROVED: News(
        Kind.BUSINESS_CHECKED,
        "Your business is approved",
        "You can take larger payments now.",
        "/dashboard",
    ),
    Event.BUSINESS_REFUSED: News(
        Kind.BUSINESS_CHECKED,
        "We couldn't approve your business",
        "Read why, and send your papers again.",
        "/dashboard/papers",
    ),
    Event.YOU_PAID: News(None, "You paid {amount}", "", "/receipt/{to}"),
    Event.NOT_PAID: News(
        None,
        "Your payment of {amount} didn't go through",
        "You haven't been charged.",
        "/receipt/{to}",
    ),
    Event.YOU_GOT_BACK: News(None, "You got {amount} back", "", "/receipt/{to}"),
}
# First in the list in the app until they were seen, so sales never hide them
PROBLEMS = [
    Event.PAYOUT_FAILED,
    Event.PAYOUT_WAITING,
    Event.PAYOUT_REFUSED,
    Event.REFUND_FAILED,
    Event.ACCOUNT_CHANGED,
    Event.SHOP_PAUSED,
    Event.BUSINESS_REFUSED,
]
CUSTOMER_EVENTS = [event for event, news in NEWS.items() if news.kind is None]
SIMULATED = "Simulated. No real money moved."


def page_of(event: Event, to: uuid.UUID, payment_id: uuid.UUID | None) -> str:
    page = NEWS[event].path.format(to=to)
    return f"{page}?payment={payment_id}" if payment_id else page


def switched_on() -> bool:
    return all(
        (
            settings.FIREBASE_PROJECT_ID,
            settings.FIREBASE_API_KEY,
            settings.FIREBASE_APP_ID,
            settings.FIREBASE_SENDER_ID,
            settings.FIREBASE_VAPID_KEY,
            settings.FIREBASE_CLIENT_EMAIL,
            settings.FIREBASE_PRIVATE_KEY,
        )
    )


async def record_news(
    event: Event,
    merchant_id: uuid.UUID,
    about: uuid.UUID,
    amount: int,
    session: AsyncSession,
    *,
    simulated: bool,
    payment_id: uuid.UUID | None = None,
) -> None:
    """For the list in the app. The caller commits it with the change itself, and calls
    this last, because the list expects it to be there within a moment."""
    await session.exec(
        insert(NewsItem)
        .values(
            id=uuid.uuid4(),
            merchant_id=merchant_id,
            event=event.value,
            about=about,
            payment_id=payment_id,
            amount=amount,
            simulated=simulated,
            created_at=utc_now(),
        )
        .on_conflict_do_nothing(index_elements=["event", "about"])
    )


def notify(
    event: Event,
    to: uuid.UUID,
    about: uuid.UUID,
    amount: int = 0,
    *,
    simulated: bool,
    payment_id: uuid.UUID | None = None,
) -> None:
    """Tell the team of a shop, or who follows a payment, in the background.

    Call it once the change is saved. The same event about the same thing shows once.
    """
    if not switched_on():
        return
    from backend.app.notifications.tasks import send_notification_task

    try:
        send_notification_task.apply_async(
            kwargs={
                "event": event.value,
                "to": str(to),
                "about": str(about),
                "amount": amount,
                "simulated": simulated,
                "payment_id": payment_id and str(payment_id),
            },
            expires=firebase.KEEP_SECONDS,
            # Whoever saved the money must not wait for a broken queue
            retry=False,
        )
    except Exception as e:
        logger.warning(f"No notification of {event.value}: {type(e).__name__}")


async def deliver(
    event: str,
    to: str,
    about: str,
    amount: int,
    simulated: bool,
    payment_id: str | None = None,
) -> None:
    """Runs in the background. Never raises: nobody waits for this."""
    try:
        await _deliver(
            Event(event),
            uuid.UUID(to),
            uuid.UUID(about),
            amount,
            simulated,
            uuid.UUID(payment_id) if payment_id else None,
        )
    except Exception as e:
        # Only the kind of error, because the rest can hold a device or our key
        logger.error(f"No notification of {event} {about}: {type(e).__name__}")


async def _deliver(
    event: Event,
    to: uuid.UUID,
    about: uuid.UUID,
    amount: int,
    simulated: bool,
    payment_id: uuid.UUID | None,
) -> None:
    news = NEWS[event]
    async with async_session() as session:
        devices = (
            await _listeners(news.kind, to, session)
            if news.kind
            else await _followers(to, session)
        )
    if not devices:
        return
    gone = await firebase.send(
        firebase.Message(
            title=news.title.format(amount=cedis(amount)),
            body=" ".join(filter(None, (news.body, SIMULATED if simulated else ""))),
            path=page_of(event, to, payment_id),
            tag=f"{event.value}:{about}",
        ),
        devices,
    )
    if gone:
        async with async_session() as session:
            for table in (Device, Follower):
                await session.exec(
                    delete(table).where(col(table.installation_id).in_(gone))
                )
            await session.commit()


async def _listeners(
    kind: Kind, merchant_id: uuid.UUID, session: AsyncSession
) -> list[str]:
    """Devices of people who may hear this now, and want to"""
    roles = [role for role in MerchantRole if kind in kinds_for(role)]
    query = (
        select(Device.installation_id)
        .join(MerchantMember, col(MerchantMember.user_id) == col(Device.user_id))
        .join(User, col(User.id) == col(Device.user_id))
        .join(UserSession, col(UserSession.id) == col(Device.session_id))
        .where(
            MerchantMember.merchant_id == merchant_id,
            col(MerchantMember.role).in_(roles),
            User.status == AccountStatus.ACTIVE,
            col(UserSession.revoked_at).is_(None),
            UserSession.expires_at > utc_now(),
        )
    )
    if kind not in ALWAYS_ON:
        query = query.where(
            ~exists().where(
                col(SwitchedOff.user_id) == col(Device.user_id),
                col(SwitchedOff.merchant_id) == merchant_id,
                col(SwitchedOff.kind) == kind,
            )
        )
    return list((await session.exec(query)).all())


async def _followers(payment_id: uuid.UUID, session: AsyncSession) -> list[str]:
    devices = await session.exec(
        select(Follower.installation_id).where(Follower.payment_id == payment_id)
    )
    return list(devices.all())


def _check_switched_on() -> None:
    if not switched_on():
        raise api_error(503, "Notifications are not switched on yet")


async def register(
    user_id: uuid.UUID,
    session_id: uuid.UUID,
    installation_id: str,
    session: AsyncSession,
) -> None:
    """Also when this browser opens the dashboard again. Safe to repeat."""
    _check_switched_on()
    # The browser may have been someone else's before
    details = {"user_id": user_id, "session_id": session_id, "seen_at": utc_now()}
    await session.exec(
        insert(Device)
        .values(id=uuid.uuid4(), installation_id=installation_id, **details)
        .on_conflict_do_update(index_elements=["installation_id"], set_=details)
    )
    newest = (
        select(Device.id)
        .where(Device.user_id == user_id)
        .order_by(col(Device.seen_at).desc())
        .limit(DEVICES_PER_PERSON)
    )
    await session.exec(
        delete(Device).where(
            col(Device.user_id) == user_id, col(Device.id).not_in(newest)
        )
    )
    await session.commit()


async def forget(
    user_id: uuid.UUID, installation_id: str, session: AsyncSession
) -> None:
    await session.exec(
        delete(Device).where(
            col(Device.user_id) == user_id,
            col(Device.installation_id) == installation_id,
        )
    )
    await session.commit()


async def forget_sessions(ids: list[uuid.UUID], session: AsyncSession) -> None:
    """When people sign out. The caller commits."""
    await session.exec(delete(Device).where(col(Device.session_id).in_(ids)))


async def follow(
    payment_id: uuid.UUID, installation_id: str, session: AsyncSession
) -> None:
    """For a customer, about this payment only. Safe to repeat."""
    _check_switched_on()
    details = {"created_at": utc_now()}
    await session.exec(
        insert(Follower)
        .values(payment_id=payment_id, installation_id=installation_id, **details)
        .on_conflict_do_update(
            index_elements=["payment_id", "installation_id"], set_=details
        )
    )
    newest = (
        select(Follower.installation_id)
        .where(Follower.payment_id == payment_id)
        .order_by(col(Follower.created_at).desc())
        .limit(DEVICES_PER_PAYMENT)
    )
    await session.exec(
        delete(Follower).where(
            col(Follower.payment_id) == payment_id,
            col(Follower.installation_id).not_in(newest),
        )
    )
    await session.commit()


async def unfollow(
    payment_id: uuid.UUID, installation_id: str, session: AsyncSession
) -> None:
    await session.exec(
        delete(Follower).where(
            col(Follower.payment_id) == payment_id,
            col(Follower.installation_id) == installation_id,
        )
    )
    await session.commit()


async def forget_followers(finished: Select, session: AsyncSession) -> None:
    """Of the payments whose ids this query gives"""
    await session.exec(delete(Follower).where(col(Follower.payment_id).in_(finished)))
    await session.commit()


def kinds_for(role: MerchantRole) -> list[Kind]:
    allowed = ROLE_PERMISSIONS[role]
    return [kind for kind, needed in AUDIENCE.items() if needed in allowed]


async def switched_off(member: MerchantMember, session: AsyncSession) -> set[Kind]:
    kinds = await session.exec(
        select(SwitchedOff.kind).where(
            SwitchedOff.user_id == member.user_id,
            SwitchedOff.merchant_id == member.merchant_id,
        )
    )
    return set(kinds.all()) - ALWAYS_ON


async def switch(
    member: MerchantMember, kind: Kind, on: bool, session: AsyncSession
) -> None:
    if kind not in kinds_for(member.role):
        raise api_error(
            403, "Your role does not allow this", "Ask the owner of the business"
        )
    if kind in ALWAYS_ON and not on:
        raise api_error(409, "This one can't be switched off, for your safety")
    row = {"user_id": member.user_id, "merchant_id": member.merchant_id, "kind": kind}
    if on:
        await session.exec(
            delete(SwitchedOff).where(
                *(getattr(SwitchedOff, name) == value for name, value in row.items())
            )
        )
    else:
        await session.exec(insert(SwitchedOff).values(**row).on_conflict_do_nothing())
    await session.commit()
