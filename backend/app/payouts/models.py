import uuid
from datetime import date, datetime
from enum import Enum

from sqlalchemy import BigInteger, CheckConstraint, Index, UniqueConstraint, text
from sqlalchemy.dialects import postgresql as pg
from sqlmodel import Column, Field, SQLModel

from backend.app.auth.models import utc_now


class PayoutAccount(SQLModel, table=True):
    """Where a shop's money goes. A draft until its owner confirms it with a code."""

    __table_args__ = (
        CheckConstraint("number ~ '^[0-9]{10,16}$'", name="payoutaccount_number"),
        Index("ix_payoutaccount_merchant_id", "merchant_id"),
        Index(
            "payoutaccount_one_in_use",
            "merchant_id",
            unique=True,
            postgresql_where=text(
                "confirmed_at is not null and ended_at is null and starts_at is null"
            ),
        ),
        Index(
            "payoutaccount_one_change",
            "merchant_id",
            unique=True,
            postgresql_where=text("ended_at is null and starts_at is not null"),
        ),
        CheckConstraint(
            "confirmed_at is not null or (starts_at is null and ended_at is null)",
            name="payoutaccount_draft",
        ),
    )

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    merchant_id: uuid.UUID = Field(foreign_key="merchant.id")
    created_by: uuid.UUID | None = Field(
        default=None, foreign_key="user.id", ondelete="SET NULL"
    )
    institution: str = Field(max_length=20)  # a code from institutions.py
    number: str = Field(max_length=16)
    # As the provider gave it, never typed by the owner
    holder_name: str = Field(max_length=100)
    provider: str = Field(max_length=20)
    created_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(pg.TIMESTAMP(timezone=True), nullable=False),
    )
    confirmed_at: datetime | None = Field(
        default=None, sa_column=Column(pg.TIMESTAMP(timezone=True))
    )

    # When it takes over from the one in use. Empty for that one. See get_accounts
    starts_at: datetime | None = Field(
        default=None, sa_column=Column(pg.TIMESTAMP(timezone=True))
    )
    # When it was cancelled, or another one took over
    ended_at: datetime | None = Field(
        default=None, sa_column=Column(pg.TIMESTAMP(timezone=True))
    )
    # Since when nothing is sent to it, because it could not receive a payout
    stopped_at: datetime | None = Field(
        default=None, sa_column=Column(pg.TIMESTAMP(timezone=True))
    )

    # Only a hash of the emailed code is stored
    code_hash: str = Field(max_length=64, default="")
    code_expires_at: datetime | None = Field(
        default=None, sa_column=Column(pg.TIMESTAMP(timezone=True))
    )
    code_attempts: int = Field(default=0)


class PayoutStatus(str, Enum):
    WAITING = "waiting"  # large, so our staff check it before it is sent
    SENDING = "sending"  # until the provider says how it ended
    PAID = "paid"
    FAILED = "failed"  # the money is back in the balance


class PayoutFailure(str, Enum):
    ACCOUNT = "account"  # the account can't receive it
    PROVIDER = "provider"  # something went wrong on their side
    NOT_SENT = "not_sent"  # the provider never got it
    REFUSED = "refused"  # by our staff, so it was never sent


class Payout(SQLModel, table=True):
    """Money sent to a shop. The payments it covers point to it."""

    __table_args__ = (
        # At most one for each payday, however often the job runs
        UniqueConstraint("merchant_id", "payday"),
        CheckConstraint(
            "amount > 0 and amount = sales - fees - refunds - held_back + released"
            " + left_over",
            name="payout_amount",
        ),
        Index("ix_payout_merchant_id_created_at", "merchant_id", "created_at", "id"),
        Index(
            "ix_payout_next_check_at",
            "next_check_at",
            postgresql_where=text("status = 'SENDING'"),
        ),
    )

    # The provider gets this as our reference, so it can never pay twice for it
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    merchant_id: uuid.UUID = Field(foreign_key="merchant.id")
    account_id: uuid.UUID = Field(foreign_key="payoutaccount.id")
    # Empty when it was sent by hand for a demo
    payday: date | None = Field(default=None)

    # Pesewas. How the amount was made up never changes afterwards
    amount: int = Field(sa_type=BigInteger)
    sales: int = Field(sa_type=BigInteger)
    fees: int = Field(sa_type=BigInteger)
    refunds: int = Field(default=0, sa_type=BigInteger)
    # Part of these payments that waits, and what waited from earlier ones
    held_back: int = Field(default=0, sa_type=BigInteger)
    released: int = Field(default=0, sa_type=BigInteger)
    # Came back: earlier payouts that failed, and refunds that failed after a payout
    # had counted them
    left_over: int = Field(sa_type=BigInteger)

    status: PayoutStatus = Field(default=PayoutStatus.SENDING)
    failure_reason: PayoutFailure | None = Field(default=None)
    provider: str = Field(max_length=20)
    created_at: datetime = Field(
        sa_column=Column(pg.TIMESTAMP(timezone=True), nullable=False)
    )
    completed_at: datetime | None = Field(
        default=None, sa_column=Column(pg.TIMESTAMP(timezone=True))
    )
    # When the provider was asked. A large one can wait for days before that
    sent_at: datetime | None = Field(
        default=None, sa_column=Column(pg.TIMESTAMP(timezone=True))
    )
    # When to ask the provider again, while it is on its way
    next_check_at: datetime = Field(
        sa_column=Column(pg.TIMESTAMP(timezone=True), nullable=False)
    )


class PayoutApproval(SQLModel, table=True):
    """One of our staff checked a large payout, to be sent to this account"""

    payout_id: uuid.UUID = Field(foreign_key="payout.id", primary_key=True)
    user_id: uuid.UUID = Field(foreign_key="user.id", primary_key=True)
    # Another account needs new approvals
    account_id: uuid.UUID = Field(foreign_key="payoutaccount.id", primary_key=True)
    created_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(pg.TIMESTAMP(timezone=True), nullable=False),
    )


class Payday(SQLModel, table=True):
    """A day on which every shop has had its turn"""

    day: date = Field(primary_key=True)


class Holiday(SQLModel, table=True):
    """A public holiday in Ghana, when no payouts go out"""

    day: date = Field(primary_key=True)
    name: str = Field(max_length=100)


class HolidayYear(SQLModel, table=True):
    """Someone compared the holidays of this year with what the government announced.
    Other years are only what we expect"""

    year: int = Field(primary_key=True, sa_column_kwargs={"autoincrement": False})
    confirmed_at: datetime = Field(
        sa_column=Column(pg.TIMESTAMP(timezone=True), nullable=False)
    )
    confirmed_by: uuid.UUID = Field(foreign_key="user.id")
