"""The record of every pesewa. The database refuses changes to it, see migration 0002."""

import uuid
from datetime import datetime
from enum import Enum

from sqlalchemy import BigInteger, CheckConstraint
from sqlalchemy.dialects import postgresql as pg
from sqlmodel import Column, Field, SQLModel

from backend.app.auth.models import utc_now


class AccountKind(str, Enum):
    PROVIDER = "provider"  # money a payment provider holds for us
    MERCHANT = "merchant"  # money we owe a merchant
    FEES = "fees"  # what we earned
    IN_TRANSIT = "in_transit"  # payouts a provider has not confirmed yet


class LedgerAccount(SQLModel, table=True):
    id: int | None = Field(default=None, sa_type=BigInteger, primary_key=True)
    code: str = Field(max_length=100, unique=True)
    kind: AccountKind
    merchant_id: uuid.UUID | None = Field(default=None, foreign_key="merchant.id")


class LedgerTransaction(SQLModel, table=True):
    """One movement of money. Its entries always add up to zero."""

    id: int | None = Field(default=None, sa_type=BigInteger, primary_key=True)
    # What caused it. Unique, so nothing can be recorded twice
    key: str = Field(max_length=100, unique=True)
    created_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(pg.TIMESTAMP(timezone=True), nullable=False),
    )


class LedgerEntry(SQLModel, table=True):
    __table_args__ = (CheckConstraint("amount <> 0", name="ledgerentry_amount"),)

    id: int | None = Field(default=None, sa_type=BigInteger, primary_key=True)
    transaction_id: int = Field(
        foreign_key="ledgertransaction.id", index=True, sa_type=BigInteger
    )
    account_id: int = Field(
        foreign_key="ledgeraccount.id", index=True, sa_type=BigInteger
    )
    # Pesewas. Money held for us is positive; money we owe or earned is negative
    amount: int = Field(sa_type=BigInteger)
