import uuid
from datetime import datetime
from enum import Enum

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Index,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects import postgresql as pg
from sqlmodel import Column, Field, SQLModel

from backend.app.auth.models import utc_now


class Channel(str, Enum):
    MTN = "mtn"
    TELECEL = "telecel"
    AT = "at"
    CARD = "card"


class PaymentStatus(str, Enum):
    PENDING = "pending"  # waiting for the customer or the provider
    PAID = "paid"
    FAILED = "failed"


class FailureReason(str, Enum):
    DECLINED = "declined"
    CANCELLED = "cancelled"  # by the customer, on the card page
    INSUFFICIENT_FUNDS = "insufficient_funds"
    NO_ANSWER = "no_answer"
    NOT_SENT = "not_sent"  # the provider never got it


class RefundStatus(str, Enum):
    SENDING = "sending"
    REFUNDED = "refunded"
    FAILED = "failed"


class RefundFailure(str, Enum):
    ACCOUNT = "account"  # the wallet or card can't receive money
    PROVIDER = "provider"
    NOT_SENT = "not_sent"  # the provider never got it


class RequestStatus(str, Enum):
    WAITING = "waiting"
    PAID = "paid"
    EXPIRED = "expired"
    CANCELLED = "cancelled"


class AmountRequest(SQLModel, table=True):
    """A shop asks for an exact amount, once. See requests.py for its status."""

    __table_args__ = (
        CheckConstraint("amount > 0", name="amountrequest_amount"),
        Index(
            "ix_amountrequest_merchant_id_created_at", "merchant_id", "created_at", "id"
        ),
    )

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    merchant_id: uuid.UUID = Field(foreign_key="merchant.id")
    created_by: uuid.UUID | None = Field(
        default=None, foreign_key="user.id", ondelete="SET NULL"
    )
    # In the link and QR code
    code: str = Field(max_length=12, unique=True)
    amount: int = Field(sa_type=BigInteger)  # pesewas
    note: str = Field(max_length=140)
    created_at: datetime = Field(
        sa_column=Column(pg.TIMESTAMP(timezone=True), nullable=False)
    )
    expires_at: datetime = Field(
        sa_column=Column(pg.TIMESTAMP(timezone=True), nullable=False)
    )
    cancelled_at: datetime | None = Field(
        default=None, sa_column=Column(pg.TIMESTAMP(timezone=True))
    )


class Payment(SQLModel, table=True):
    __table_args__ = (
        UniqueConstraint("merchant_id", "idempotency_key"),
        CheckConstraint("amount > 0", name="payment_amount"),
        CheckConstraint("fee between 0 and amount", name="payment_fee"),
        CheckConstraint(
            "(channel in ('MTN', 'TELECEL', 'AT')) = (customer_phone is not null)",
            name="payment_customer",
        ),
        CheckConstraint("refunded between 0 and amount", name="payment_refunded"),
        CheckConstraint("held between 0 and amount - fee", name="payment_held"),
        CheckConstraint(
            "(held > 0) = (held_until is not null)", name="payment_held_until"
        ),
        CheckConstraint("card_last4 ~ '^[0-9]{4}$'", name="payment_card_last4"),
        Index("ix_payment_merchant_id_created_at", "merchant_id", "created_at", "id"),
        # When it finished, or started while it is still waiting
        Index(
            "ix_payment_merchant_id_moment",
            "merchant_id",
            text("coalesce(completed_at, created_at)"),
        ),
        Index(
            "ix_payment_next_check_at",
            "next_check_at",
            postgresql_where=text("status = 'PENDING'"),
        ),
        Index(
            "ix_payment_request_id",
            "request_id",
            postgresql_where=text("request_id is not null"),
        ),
        Index(
            "ix_payment_payout_id",
            "payout_id",
            postgresql_where=text("payout_id is not null"),
        ),
        Index(
            "ix_payment_not_paid_out",
            "merchant_id",
            "completed_at",
            postgresql_where=text("status = 'PAID' and payout_id is null"),
        ),
        Index(
            "ix_payment_released_payout_id",
            "released_payout_id",
            postgresql_where=text("released_payout_id is not null"),
        ),
        Index(
            "ix_payment_held",
            "merchant_id",
            postgresql_where=text("held > 0 and released_payout_id is null"),
        ),
        # Not for paid ones too: money that did arrive twice must still be saved
        Index(
            "payment_one_attempt_at_a_time",
            "request_id",
            unique=True,
            postgresql_where=text("status = 'PENDING'"),
        ),
    )

    # The provider gets this as our reference, so it can never charge twice for it
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    merchant_id: uuid.UUID = Field(foreign_key="merchant.id")
    requested_by: uuid.UUID | None = Field(
        default=None, foreign_key="user.id", ondelete="SET NULL"
    )
    # When it pays a request for an exact amount
    request_id: uuid.UUID | None = Field(default=None, foreign_key="amountrequest.id")
    # The first payout after it was paid. Set before that payout itself is saved
    payout_id: uuid.UUID | None = Field(
        default=None,
        sa_column=Column(
            ForeignKey("payout.id", deferrable=True, initially="DEFERRED")
        ),
    )
    # The part of the shop's share that waits, and until when. Fixed when it is paid,
    # and less of it counts after a refund: see service.HELD
    held: int = Field(default=0, sa_type=BigInteger)
    held_until: datetime | None = Field(
        default=None, sa_column=Column(pg.TIMESTAMP(timezone=True))
    )
    # The payout that no longer left it out
    released_payout_id: uuid.UUID | None = Field(
        default=None,
        sa_column=Column(
            ForeignKey("payout.id", deferrable=True, initially="DEFERRED")
        ),
    )
    # Which address a customer paid from, scrambled. Empty when the shop asked
    visitor: str | None = Field(default=None, max_length=64)
    idempotency_key: str = Field(max_length=100)

    # Pesewas. The fee is fixed when the payment starts
    amount: int = Field(sa_type=BigInteger)
    fee: int = Field(sa_type=BigInteger)
    # All its refunds that didn't fail, also those on their way. See refunds.py
    refunded: int = Field(default=0, sa_type=BigInteger)
    channel: Channel
    customer_phone: str | None = Field(default=None, max_length=12)  # not for cards
    # All we ever know about a card, and only from the provider
    card_brand: str | None = Field(default=None, max_length=20)
    card_last4: str | None = Field(default=None, max_length=4)
    description: str = Field(max_length=140)

    status: PaymentStatus = Field(default=PaymentStatus.PENDING)
    failure_reason: FailureReason | None = Field(default=None)
    provider: str = Field(max_length=20)

    created_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(pg.TIMESTAMP(timezone=True), nullable=False),
    )
    completed_at: datetime | None = Field(
        default=None, sa_column=Column(pg.TIMESTAMP(timezone=True))
    )
    # When to ask the provider again, while the payment is pending
    next_check_at: datetime = Field(
        sa_column=Column(pg.TIMESTAMP(timezone=True), nullable=False)
    )


class Refund(SQLModel, table=True):
    """Money back to the wallet or card a payment came from"""

    __table_args__ = (
        UniqueConstraint("merchant_id", "idempotency_key"),
        CheckConstraint("amount > 0", name="refund_amount"),
        Index("ix_refund_payment_id", "payment_id"),
        Index("ix_refund_merchant_id_created_at", "merchant_id", "created_at"),
        Index(
            "ix_refund_failed",
            "merchant_id",
            "completed_at",
            postgresql_where=text("status = 'FAILED'"),
        ),
        Index(
            "ix_refund_payout_id",
            "payout_id",
            postgresql_where=text("payout_id is not null"),
        ),
        Index(
            "ix_refund_not_in_a_payout",
            "merchant_id",
            postgresql_where=text("status != 'FAILED' and payout_id is null"),
        ),
        Index(
            "ix_refund_next_check_at",
            "next_check_at",
            postgresql_where=text("status = 'SENDING'"),
        ),
    )

    # The provider gets this as our reference, so it can never refund twice for it
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    merchant_id: uuid.UUID = Field(foreign_key="merchant.id")
    payment_id: uuid.UUID = Field(foreign_key="payment.id")
    made_by: uuid.UUID | None = Field(
        default=None, foreign_key="user.id", ondelete="SET NULL"
    )
    # The payout it was taken from, or that would have been larger without it.
    # Set before that payout itself is saved
    payout_id: uuid.UUID | None = Field(
        default=None,
        sa_column=Column(
            ForeignKey("payout.id", deferrable=True, initially="DEFERRED")
        ),
    )
    idempotency_key: str = Field(max_length=100)
    amount: int = Field(sa_type=BigInteger)  # pesewas

    status: RefundStatus = Field(default=RefundStatus.SENDING)
    failure_reason: RefundFailure | None = Field(default=None)
    provider: str = Field(max_length=20)
    created_at: datetime = Field(
        sa_column=Column(pg.TIMESTAMP(timezone=True), nullable=False)
    )
    completed_at: datetime | None = Field(
        default=None, sa_column=Column(pg.TIMESTAMP(timezone=True))
    )
    # When to ask the provider again, while it is on its way
    next_check_at: datetime = Field(
        sa_column=Column(pg.TIMESTAMP(timezone=True), nullable=False)
    )
