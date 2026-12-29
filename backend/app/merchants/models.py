import uuid
from datetime import datetime
from enum import Enum

from sqlalchemy import UniqueConstraint
from sqlalchemy.dialects import postgresql as pg
from sqlmodel import Column, Field, SQLModel

from backend.app.auth.models import utc_now


class MerchantRole(str, Enum):
    OWNER = "owner"
    ADMIN = "admin"
    DEVELOPER = "developer"
    CASHIER = "cashier"


class Merchant(SQLModel, table=True):
    """A business that accepts payments"""

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    business_name: str = Field(max_length=100)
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
