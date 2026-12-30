import uuid
from datetime import datetime
from enum import Enum

from sqlalchemy import BigInteger, Index, UniqueConstraint
from sqlalchemy.dialects import postgresql as pg
from sqlmodel import Column, Field, SQLModel

from backend.app.auth.models import utc_now


class Kind(str, Enum):
    """What people can switch on and off"""

    PAYMENT_RECEIVED = "payment_received"
    PAYOUT_SENT = "payout_sent"
    PAYOUT_PROBLEM = "payout_problem"  # failed, or waiting for a check
    ACCOUNT_CHANGED = "account_changed"
    REFUND_FAILED = "refund_failed"
    SHOP_PAUSED = "shop_paused"  # or continues
    TERMS_CHANGED = "terms_changed"  # its fee, or its limits
    BUSINESS_CHECKED = "business_checked"  # approved, or refused


class NewsItem(SQLModel, table=True):
    """Something that happened in a shop, for the list behind the bell.

    One for the whole team. Who sees it is decided when it is read.
    """

    __table_args__ = (
        # However often a provider repeats itself
        UniqueConstraint("event", "about"),
        Index("ix_newsitem_merchant_id_created_at", "merchant_id", "created_at"),
    )

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    merchant_id: uuid.UUID = Field(foreign_key="merchant.id", ondelete="CASCADE")
    # An Event of the service. Its text is made when it is read
    event: str = Field(max_length=32)
    # The payment, for example
    about: uuid.UUID
    # The one its page opens, also for a refund
    payment_id: uuid.UUID | None = None
    amount: int = Field(sa_type=BigInteger)  # pesewas
    simulated: bool
    created_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(pg.TIMESTAMP(timezone=True), nullable=False, index=True),
    )


class NewsSeen(SQLModel, table=True):
    """Up to when a person has seen the list, whichever device they used"""

    user_id: uuid.UUID = Field(
        foreign_key="user.id", primary_key=True, ondelete="CASCADE"
    )
    up_to: datetime = Field(
        sa_column=Column(pg.TIMESTAMP(timezone=True), nullable=False)
    )


class Device(SQLModel, table=True):
    """A browser that someone turned notifications on in, while they are signed in"""

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    # What Firebase calls this browser. Never logged
    installation_id: str = Field(max_length=255, unique=True)
    user_id: uuid.UUID = Field(foreign_key="user.id", index=True, ondelete="CASCADE")
    session_id: uuid.UUID = Field(
        foreign_key="usersession.id", index=True, ondelete="CASCADE"
    )
    # The last time this browser opened the dashboard
    seen_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(pg.TIMESTAMP(timezone=True), nullable=False),
    )


class Follower(SQLModel, table=True):
    """A customer's browser that wants to hear about one payment. No account needed"""

    payment_id: uuid.UUID = Field(
        foreign_key="payment.id", primary_key=True, ondelete="CASCADE"
    )
    installation_id: str = Field(max_length=255, primary_key=True)
    created_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(pg.TIMESTAMP(timezone=True), nullable=False),
    )


class SwitchedOff(SQLModel, table=True):
    """A kind that one person doesn't want to hear about for one shop"""

    user_id: uuid.UUID = Field(
        foreign_key="user.id", primary_key=True, ondelete="CASCADE"
    )
    merchant_id: uuid.UUID = Field(
        foreign_key="merchant.id", primary_key=True, ondelete="CASCADE"
    )
    kind: Kind = Field(primary_key=True)
