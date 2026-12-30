import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, StringConstraints

from backend.app.auth.models import AccountStatus, StaffRole
from backend.app.auth.schema import Email
from backend.app.core.phone import HiddenPhone
from backend.app.merchants.models import (
    FileKind,
    MerchantKind,
    MerchantRole,
    Paused,
)
from backend.app.merchants.schema import PapersView
from backend.app.payments.schema import RefundView
from backend.app.payouts.schema import PayoutAccountView
from backend.app.staff.models import ChangeKind, ChangeStatus

AppCode = Annotated[str, Field(min_length=1, max_length=20)]


class Code(BaseModel):
    """From the authenticator app, or a backup code"""

    code: AppCode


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


# Without control characters, as it ends up in the log
StaffName = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=50,
        pattern=r"^[^\x00-\x1f\x7f]*$",
    ),
]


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


class ListedShop(ShopName):
    """Nothing private, because a look at the list is not in the log"""

    created_at: datetime
    paused: Paused
    papers_wait: bool


class ListedShops(BaseModel):
    shops: list[ListedShop]
    # Send this as "before" to get the next page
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


# The borders of each are in merchants/terms.py
Pesewas = Annotated[int, Field(strict=True, ge=0, le=10**15)]


class Reason(BaseModel):
    reason: Annotated[str, Lines, Field(min_length=3, max_length=500)]


class AskOrDo(Reason):
    """A colleague has to approve it, unless an admin sends a new code"""

    code: AppCode | None = None


class NewColleague(AskOrDo):
    code: AppCode
    email: Email
    first_name: StaffName
    last_name: StaffName
    role: StaffRole


class NewRole(AskOrDo):
    code: AppCode
    role: StaffRole


class WhyStopped(Reason):
    # Then the shop never hears the reason
    about_fraud: bool


class NewPause(WhyStopped):
    level: Literal["payouts", "all"]


class NewFee(AskOrDo):
    # 195 is 1.95%
    fee_bps: StrictInt


class ShopLimits(BaseModel):
    """Pesewas"""

    payment_limit: Pesewas
    daily_limit: Pesewas


class NewLimits(AskOrDo, ShopLimits):
    # What they saw. A rise could be a cut by now, which nobody would check
    seen: ShopLimits


class StaffPause(BaseModel):
    level: Paused
    reason: str | None
    about_fraud: bool
    at: datetime | None
    # By refusing a payout
    by_check: bool


class ChangeView(BaseModel):
    """What one of us asked for"""

    id: uuid.UUID
    kind: ChangeKind
    # Empty when it is about our own staff
    shop: ShopName | None
    # Then this is their name
    colleague: str | None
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


class PayoutApprove(Code):
    # The one they saw. Another one has to be checked again
    account_id: uuid.UUID


class AccountToPay(PayoutAccountView):
    since: datetime
    # It could not receive an earlier payout
    stopped: bool
    # When another one takes over
    changes_at: datetime | None


class UsualPayouts(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    count: int
    average: int
    largest: int


class PayoutToCheck(BaseModel):
    id: uuid.UUID
    shop: ShopName
    simulated: bool
    # Pesewas: amount = sales - fees - refunds - held_back + released + left_over
    amount: int
    sales: int
    fees: int
    refunds: int
    held_back: int
    released: int
    left_over: int
    created_at: datetime
    # In use now, which is where it goes
    account: AccountToPay | None
    usual: UsualPayouts
    paused: bool
    # How many of us have to approve it, and who did
    checks_needed: int
    approved_by: list[str]
    approved_by_me: bool


class BusinessToCheck(BaseModel):
    """Its numbers are on the shop's page, where each visit is in the log"""

    id: uuid.UUID  # of the papers
    shop: ShopName
    sent_at: datetime


class PapersDetails(BaseModel):
    """Only for those who check them"""

    id: uuid.UUID
    # Empty when they were saved with another key
    registration_number: str | None
    tin: str | None
    # Empty once the file was deleted
    file_kind: FileKind | None


class ShopPapers(PapersView):
    details: PapersDetails | None


class HolidayName(BaseModel):
    name: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True,
            min_length=2,
            max_length=100,
            pattern=r"^[^\x00-\x1f\x7f]*$",
        ),
    ]


class NewHoliday(HolidayName):
    day: date


class SeenHolidays(BaseModel):
    """What someone compared before they confirm a year"""

    days: list[date] = Field(max_length=366)


class HolidayView(BaseModel):
    day: date
    name: str
    can_change: bool


class YearOfHolidays(BaseModel):
    year: int
    # That can be opened
    years: list[int]
    days: list[HolidayView]
    # Until then they are only what we expect
    confirmed_at: datetime | None
    confirmed_by: str | None
    # Between which days one can be added
    first_change: date
    last_change: date


class MoneyCheckView(BaseModel):
    """What the check of one day found, for one provider"""

    id: str
    day: date
    provider: str
    simulated: bool
    checked_at: datetime
    # Pesewas, both without what was under way
    held: int  # says the provider
    recorded: int  # in our ledger
    difference: int


class MoneyChecks(BaseModel):
    # Newest first
    checks: list[MoneyCheckView]
    # Send this as "before" to get older ones
    next: date | None


class MoneyProblem(BaseModel):
    provider: str
    simulated: bool
    # The last one, when it found a difference
    check: MoneyCheckView | None
    # How many payments, refunds and payouts are under way for more than a day
    late: int
    late_since: datetime | None


class ToDo(BaseModel):
    # That sent their papers, oldest first
    businesses: list[BusinessToCheck]
    # Large ones that wait for a check, oldest first
    payouts: list[PayoutToCheck]
    # What doesn't add up at a provider
    money: list[MoneyProblem]
    # The year whose holidays someone has to confirm
    holidays: int | None
    # For this person to answer, oldest first
    waiting: list[ChangeView]
    # What they asked for themselves, newest first
    mine: list[ChangeView]
    # Of the lines behind the bell. Send them back once the page shows them
    ids: list[str] = []


class BellLine(BaseModel):
    """The same as a shop's NewsLine"""

    id: str
    # Shown until someone closes it
    problem: bool = False
    title: str
    text: str = ""
    path: str  # the page it opens
    simulated: bool = False
    shop: str | None = None  # its name is in the title
    created_at: datetime
    new: bool = False


class Bell(BaseModel):
    news: list[BellLine]


class SeenIds(BaseModel):
    ids: list[Annotated[str, Field(max_length=100)]] = Field(max_length=1000)


class ShopState(BaseModel):
    pause: StaffPause | None
    fee_bps: int
    # Pesewas
    payment_limit: int
    daily_limit: int
    # What waits for a colleague: to let it continue, another fee, and higher limits
    request: ChangeView | None
    fee_request: ChangeView | None
    limits_request: ChangeView | None


class ShopPage(ShopName, ShopState):
    kind: MerchantKind
    created_at: datetime
    balance: int
    team: list[TeamMember]
    # Where payouts go, and the account that takes over later
    account: PayoutAccountView | None
    change: PayoutAccountView | None
    # Of the registered business, if it sent any
    papers: ShopPapers | None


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
