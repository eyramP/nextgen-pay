import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from backend.app.auth.models import AccountStatus, StaffRole
from backend.app.core.phone import HiddenPhone
from backend.app.merchants.models import MerchantKind, MerchantRole, Paused
from backend.app.payments.schema import RefundView
from backend.app.payouts.schema import PayoutAccountView
from backend.app.staff.models import ChangeKind, ChangeStatus


class Code(BaseModel):
    """From the authenticator app, or a backup code"""

    code: str = Field(min_length=1, max_length=20)


class Setup(BaseModel):
    """Only shown while setting up"""

    key: str  # to type when the QR code can't be scanned
    link: str  # what the QR code holds


class BackupCodes(BaseModel):
    """Only shown once"""

    backup_codes: list[str]


class TimeLeft(BaseModel):
    """Until this person is signed out by itself"""

    seconds_left: int
    can_stay: bool  # not once they have been signed in for as long as is allowed


class Person(BaseModel):
    """Who works for us"""

    id: uuid.UUID
    name: str
    email: str
    role: StaffRole
    has_authenticator: bool


class ShopName(BaseModel):
    id: uuid.UUID
    code: str
    business_name: str


class LogLine(BaseModel):
    id: int
    at: datetime
    event: str
    by: str | None  # nobody when it was done on the server
    about: str | None
    shop: ShopName | None
    detail: str | None


class LogPage(BaseModel):
    lines: list[LogLine]
    next: int | None  # ask for what came before this one


class Search(BaseModel):
    """Sent in the request, never in the address, because it can hold an email"""

    text: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True,
            min_length=3,
            max_length=100,
            pattern=r"^[^\x00-\x1f\x7f]*$",
        ),
    ]
    after: uuid.UUID | None = None


class FoundShop(ShopName):
    owners: list[str]  # their emails


class FoundShops(BaseModel):
    shops: list[FoundShop]
    # Send this as "after" to get the next page
    next: uuid.UUID | None


class TeamMember(BaseModel):
    name: str
    email: str
    role: MerchantRole
    status: AccountStatus


Lines = StringConstraints(
    strip_whitespace=True,
    pattern=r"^[^\x00-\x09\x0b-\x1f\x7f]*$",  # new lines are fine
)


class Reason(BaseModel):
    reason: Annotated[str, Lines, Field(min_length=3, max_length=500)]


class NewPause(Reason):
    level: Literal["payouts", "all"]
    # Then the shop never hears the reason
    about_fraud: bool


class StaffPause(BaseModel):
    level: Paused
    reason: str | None
    about_fraud: bool
    at: datetime | None


class ChangeView(BaseModel):
    """What one of us asked for"""

    id: uuid.UUID
    kind: ChangeKind
    shop: ShopName
    old: dict
    new: dict
    reason: str
    by: str
    at: datetime
    ends_at: datetime
    status: ChangeStatus
    answered_by: str | None
    # Why it was refused
    answer: str | None
    closed_at: datetime | None


class ToDo(BaseModel):
    # For this person to answer, oldest first
    waiting: list[ChangeView]
    # What they asked for themselves, newest first
    mine: list[ChangeView]


class ShopState(BaseModel):
    pause: StaffPause | None
    # To let it continue
    request: ChangeView | None


class ShopPage(ShopName, ShopState):
    kind: MerchantKind
    created_at: datetime
    fee_bps: int
    # Pesewas
    payment_limit: int
    daily_limit: int
    balance: int
    team: list[TeamMember]
    # Where payouts go, and the account that takes over later
    account: PayoutAccountView | None
    change: PayoutAccountView | None


class ShopRefund(RefundView):
    payment_id: uuid.UUID
    customer_phone: HiddenPhone | None
    card_brand: str | None
    card_last4: str | None


class ShopRefunds(BaseModel):
    refunds: list[ShopRefund]
    next: uuid.UUID | None


class NewNote(BaseModel):
    text: Annotated[str, Lines, Field(min_length=1, max_length=1000)]


class Note(BaseModel):
    id: int
    text: str
    by: str
    at: datetime


class Notes(BaseModel):
    notes: list[Note]
    next: int | None
