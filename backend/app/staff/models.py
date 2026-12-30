import uuid
from datetime import datetime
from enum import Enum

from sqlalchemy import BigInteger, Identity
from sqlalchemy.dialects import postgresql as pg
from sqlmodel import Column, Field, SQLModel

from backend.app.auth.models import utc_now


class Authenticator(SQLModel, table=True):
    """The app on the phone of someone on our staff, which makes a code every 30 seconds"""

    user_id: uuid.UUID = Field(foreign_key="user.id", primary_key=True)
    secret: str = Field(max_length=255)  # encrypted
    # Empty until a first code from it was right
    confirmed_at: datetime | None = Field(
        default=None, sa_column=Column(pg.TIMESTAMP(timezone=True))
    )
    # Which 30 seconds the last code was from, so a code works only once
    last_step: int = Field(default=0, sa_type=BigInteger)


class BackupCode(SQLModel, table=True):
    """Signs someone in once, without their phone"""

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    user_id: uuid.UUID = Field(foreign_key="user.id", index=True)
    code_hash: str = Field(max_length=64)
    used_at: datetime | None = Field(
        default=None, sa_column=Column(pg.TIMESTAMP(timezone=True))
    )


class Event(str, Enum):
    PASSWORD_FAILED = "password_failed"  # noqa: S105
    CODE_FAILED = "code_failed"
    AUTHENTICATOR_SET_UP = "authenticator_set_up"
    SIGNED_IN = "signed_in"
    SIGNED_IN_WITH_BACKUP_CODE = "signed_in_with_backup_code"
    AUTHENTICATOR_RESET = "authenticator_reset"
    SHOP_SEARCHED = "shop_searched"
    SHOP_OPENED = "shop_opened"
    NOTE_ADDED = "note_added"


class Activity(SQLModel, table=True):
    """What someone on our staff did. The database refuses to change or delete it.

    Without codes, passwords, phone numbers or account numbers.
    """

    id: int | None = Field(
        default=None,
        sa_column=Column(BigInteger, Identity(always=True), primary_key=True),
    )
    # Empty when it was done with a command on the server
    user_id: uuid.UUID | None = Field(foreign_key="user.id", index=True)
    # An Event
    event: str = Field(max_length=40)
    # The colleague it was done to
    about_user_id: uuid.UUID | None = Field(
        default=None, foreign_key="user.id", index=True
    )
    merchant_id: uuid.UUID | None = Field(
        default=None, foreign_key="merchant.id", index=True
    )
    # What was searched for, without private parts
    detail: str | None = Field(default=None, max_length=200)
    created_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(pg.TIMESTAMP(timezone=True), nullable=False, index=True),
    )


class ShopNote(SQLModel, table=True):
    """For colleagues. No reply to a shop may ever contain it, and the database refuses
    to change it."""

    id: int | None = Field(
        default=None,
        sa_column=Column(BigInteger, Identity(always=True), primary_key=True),
    )
    merchant_id: uuid.UUID = Field(foreign_key="merchant.id", index=True)
    user_id: uuid.UUID = Field(foreign_key="user.id")
    text: str = Field(max_length=1000)
    created_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(pg.TIMESTAMP(timezone=True), nullable=False),
    )
