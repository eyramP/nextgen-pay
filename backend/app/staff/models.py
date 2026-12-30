import uuid
from datetime import date, datetime
from enum import Enum

from sqlalchemy import BigInteger, Identity, Index, text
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


LONGEST_DETAIL = 600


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
    SHOP_PAUSED = "shop_paused"
    PAYOUT_APPROVED = "payout_approved"
    PAYOUT_REFUSED = "payout_refused"
    LIMITS_LOWERED = "limits_lowered"
    CHANGE_MADE = "change_made"  # by an admin, without a colleague
    CHANGE_ASKED = "change_asked"
    CHANGE_APPROVED = "change_approved"
    CHANGE_REFUSED = "change_refused"
    CHANGE_TAKEN_BACK = "change_taken_back"
    PAPERS_OPENED = "papers_opened"
    BUSINESS_APPROVED = "business_approved"
    BUSINESS_REFUSED = "business_refused"
    HOLIDAY_ADDED = "holiday_added"
    HOLIDAY_RENAMED = "holiday_renamed"
    HOLIDAY_REMOVED = "holiday_removed"
    HOLIDAYS_CONFIRMED = "holidays_confirmed"
    STAFF_REMOVED = "staff_removed"
    # With the command on the server. What admins do is a CHANGE_MADE
    STAFF_ADDED = "staff_added"
    ROLE_CHANGED = "role_changed"
    PRACTICE_SHOP_FILLED = "practice_shop_filled"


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
    # What was searched for, or the reason, without private parts
    detail: str | None = Field(default=None, max_length=LONGEST_DETAIL)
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


class ChangeKind(str, Enum):
    CONTINUE = "continue"  # a shop that is paused
    FEE = "fee"
    LIMITS = "limits"  # when one of them goes up
    COLLEAGUE = "colleague"  # someone who starts working for us
    ROLE = "role"  # of someone who works here


class ChangeStatus(str, Enum):
    WAITING = "waiting"
    APPROVED = "approved"
    REFUSED = "refused"
    TAKEN_BACK = "taken_back"
    # Too old, or what it would change or who asked has changed
    ENDED = "ended"


class StaffChange(SQLModel, table=True):
    """Something one of our staff asked for, that a colleague has to approve. What admins
    change by themselves is only in the log"""

    __table_args__ = (
        Index(
            "one_open_change_of_a_kind",
            "merchant_id",
            "kind",
            unique=True,
            postgresql_where=text("outcome is null"),
        ),
    )

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    # A ChangeKind
    kind: str = Field(max_length=20)
    # Empty when it is about our own staff
    merchant_id: uuid.UUID | None = Field(default=None, foreign_key="merchant.id")
    # The colleague whose role would change, or who was added
    about_user_id: uuid.UUID | None = Field(
        default=None, foreign_key="user.id", index=True
    )
    # What it replaces, and by what. It can't be approved once the old value is another
    old: dict = Field(sa_column=Column(pg.JSONB, nullable=False))
    new: dict = Field(sa_column=Column(pg.JSONB, nullable=False))
    reason: str = Field(max_length=500)
    asked_by: uuid.UUID = Field(foreign_key="user.id", index=True)
    created_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(pg.TIMESTAMP(timezone=True), nullable=False),
    )
    # A ChangeStatus once it is closed. Whether an open one still counts, see changes.py
    outcome: str | None = Field(default=None, max_length=20)
    closed_at: datetime | None = Field(
        default=None, sa_column=Column(pg.TIMESTAMP(timezone=True))
    )
    answered_by: uuid.UUID | None = Field(default=None, foreign_key="user.id")
    # Why it was refused
    answer: str | None = Field(default=None, max_length=500)


class SeenToDo(SQLModel, table=True):
    """What someone saw behind the bell, for as long as it waits for them"""

    user_id: uuid.UUID = Field(
        foreign_key="user.id", primary_key=True, ondelete="CASCADE"
    )
    # An id of to_do.py
    item: str = Field(primary_key=True, max_length=100)


class MorningEmail(SQLModel, table=True):
    """A day on which everyone was told what waits for them"""

    day: date = Field(primary_key=True)
