import uuid
from datetime import datetime
from enum import Enum

from sqlalchemy import BigInteger, CheckConstraint, Index, Text, UniqueConstraint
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


class PapersStatus(str, Enum):
    WAITING = "waiting"
    APPROVED = "approved"
    REFUSED = "refused"


class FileKind(str, Enum):
    JPG = "image/jpeg"
    PNG = "image/png"
    PDF = "application/pdf"


class Papers(SQLModel, table=True):
    """What an owner sent to show that the business is registered.

    The numbers are encrypted. Read them through merchants/papers.py.
    """

    __table_args__ = (
        UniqueConstraint("merchant_id", "idempotency_key"),
        # One set at a time
        Index(
            "papers_one_waiting",
            "merchant_id",
            unique=True,
            postgresql_where="status = 'WAITING'",
        ),
        CheckConstraint(
            "(status = 'WAITING') = (decided_at is null)", name="papers_decided_at"
        ),
        CheckConstraint(
            "(status = 'REFUSED') = (reason is not null)", name="papers_reason"
        ),
    )

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    merchant_id: uuid.UUID = Field(foreign_key="merchant.id", ondelete="CASCADE")
    sent_by: uuid.UUID = Field(foreign_key="user.id")
    idempotency_key: str = Field(max_length=100)
    status: PapersStatus = PapersStatus.WAITING
    registration_number: str = Field(sa_type=Text)
    tin: str = Field(sa_type=Text)
    file_kind: FileKind
    created_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(pg.TIMESTAMP(timezone=True), nullable=False),
    )
    # Who decided is in the log of our staff
    decided_at: datetime | None = Field(
        default=None, sa_column=Column(pg.TIMESTAMP(timezone=True))
    )
    # Why they were refused, which the owner reads
    reason: str | None = Field(default=None, max_length=500)


class PapersFile(SQLModel, table=True):
    """The certificate, encrypted. On its own, so that lists never load it and it can be
    deleted while the rest stays"""

    papers_id: uuid.UUID = Field(
        foreign_key="papers.id", primary_key=True, ondelete="CASCADE"
    )
    content: str = Field(sa_type=Text)
