import uuid
from datetime import datetime
from enum import Enum

from sqlalchemy import BigInteger, CheckConstraint, UniqueConstraint
from sqlalchemy.dialects import postgresql as pg
from sqlmodel import Column, Field, SQLModel

from backend.app.auth.models import utc_now


class MerchantRole(str, Enum):
    OWNER = "owner"
    ADMIN = "admin"
    DEVELOPER = "developer"
    CASHIER = "cashier"


class MerchantKind(str, Enum):
    INDIVIDUAL = "individual"  # a seller without a registered business
    BUSINESS = "business"


class Paused(str, Enum):
    """What our staff stopped. What was already started goes on"""

    NOTHING = "none"
    PAYOUTS = "payouts"
    ALL = "all"  # payouts and new payments


class Merchant(SQLModel, table=True):
    """A business that accepts payments. Make one with service.new_merchant."""

    __table_args__ = (
        CheckConstraint("fee_bps between 0 and 10000", name="merchant_fee_bps"),
        CheckConstraint(
            "payment_limit > 0 and daily_limit >= payment_limit",
            name="merchant_limits",
        ),
    )

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    # In the shop's payment link and QR code. Public, unlike the id
    code: str = Field(max_length=8, unique=True)
    business_name: str = Field(max_length=100)
    kind: MerchantKind
    # What we charge, in hundredths of a percent
    fee_bps: int
    # The most one payment can be, and the most taken in one day, in pesewas
    payment_limit: int = Field(sa_type=BigInteger)
    daily_limit: int = Field(sa_type=BigInteger)
    paused: Paused = Field(
        default=Paused.NOTHING, sa_column_kwargs={"server_default": "NOTHING"}
    )
    paused_at: datetime | None = Field(
        default=None, sa_column=Column(pg.TIMESTAMP(timezone=True))
    )
    pause_reason: str | None = Field(default=None, max_length=500)
    # Then nobody in the shop's team may see the reason, or that it is about fraud
    pause_about_fraud: bool = Field(
        default=False, sa_column_kwargs={"server_default": "false"}
    )
    # By refusing a payout. Then finance may let it continue, too
    pause_by_check: bool = Field(
        default=False, sa_column_kwargs={"server_default": "false"}
    )
    created_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(pg.TIMESTAMP(timezone=True), nullable=False),
    )


class MerchantMember(SQLModel, table=True):
    """Someone on a merchant's team. One person can work for several merchants."""

    __table_args__ = (UniqueConstraint("user_id", "merchant_id"),)

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    user_id: uuid.UUID = Field(foreign_key="user.id", ondelete="CASCADE")
    merchant_id: uuid.UUID = Field(
        foreign_key="merchant.id", index=True, ondelete="CASCADE"
    )
    role: MerchantRole
    created_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(pg.TIMESTAMP(timezone=True), nullable=False),
    )
