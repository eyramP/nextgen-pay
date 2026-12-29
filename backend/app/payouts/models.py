import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, Index, text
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
            postgresql_where=text("confirmed_at is not null"),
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

    # Only a hash of the emailed code is stored
    code_hash: str = Field(max_length=64, default="")
    code_expires_at: datetime | None = Field(
        default=None, sa_column=Column(pg.TIMESTAMP(timezone=True))
    )
    code_attempts: int = Field(default=0)
