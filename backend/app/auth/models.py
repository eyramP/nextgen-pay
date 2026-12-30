import uuid
from datetime import datetime, timezone
from enum import Enum

from sqlalchemy import func
from sqlalchemy.dialects import postgresql as pg
from sqlmodel import Column, Field, SQLModel


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class AccountStatus(str, Enum):
    PENDING = "pending"  # email not confirmed yet
    ACTIVE = "active"
    LOCKED = "locked"  # by our staff


class StaffRole(str, Enum):
    """People who work for the platform. Merchants' teams use MerchantRole."""

    SUPPORT = "support"
    COMPLIANCE = "compliance"
    FINANCE = "finance"
    ADMIN = "admin"


class User(SQLModel, table=True):
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    email: str = Field(max_length=255, unique=True, index=True)
    first_name: str = Field(max_length=50)
    last_name: str = Field(max_length=50)
    hashed_password: str = Field(max_length=255)
    status: AccountStatus = Field(default=AccountStatus.PENDING)
    staff_role: StaffRole | None = Field(default=None)

    # Only a hash of the sign-in code is stored
    otp_hash: str = Field(max_length=64, default="")
    otp_expires_at: datetime | None = Field(
        default=None, sa_column=Column(pg.TIMESTAMP(timezone=True))
    )
    otp_attempts: int = Field(default=0)

    created_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(pg.TIMESTAMP(timezone=True), nullable=False),
    )
    updated_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(
            pg.TIMESTAMP(timezone=True), nullable=False, onupdate=func.now()
        ),
    )

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}"


class UserSession(SQLModel, table=True):
    """One signed-in device. Tokens stop working once the session is revoked."""

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    user_id: uuid.UUID = Field(foreign_key="user.id", index=True, ondelete="CASCADE")
    created_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(pg.TIMESTAMP(timezone=True), nullable=False),
    )
    expires_at: datetime = Field(
        sa_column=Column(pg.TIMESTAMP(timezone=True), nullable=False)
    )
    revoked_at: datetime | None = Field(
        default=None, sa_column=Column(pg.TIMESTAMP(timezone=True))
    )
    # When someone on our staff last did something. Empty for shops, who stay signed in
    used_at: datetime | None = Field(
        default=None, sa_column=Column(pg.TIMESTAMP(timezone=True))
    )
