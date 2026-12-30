import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from backend.app.auth.models import utc_now
from backend.app.payouts.institutions import INSTITUTIONS, hidden_number
from backend.app.payouts.models import (
    Payout,
    PayoutAccount,
    PayoutFailure,
    PayoutStatus,
)
from backend.app.payouts.simulator import SIMULATOR


class AccountDetails(BaseModel):
    """As typed. The service checks them, so the errors read well."""

    institution: str = Field(max_length=20)
    number: str = Field(max_length=40)


class ConfirmCode(BaseModel):
    code: str = Field(pattern=r"^[0-9]{6}$")


class PayoutAccountView(BaseModel):
    """Never the whole number"""

    id: uuid.UUID
    institution_name: str
    number: str
    holder_name: str
    # The app must say so wherever it shows the name
    simulated: bool
    # Empty when it is used already
    starts_at: datetime | None

    @classmethod
    def of(cls, account: PayoutAccount) -> "PayoutAccountView":
        waits = account.starts_at and account.starts_at > utc_now()
        return cls(
            id=account.id,
            institution_name=INSTITUTIONS[account.institution],
            number=hidden_number(account.institution, account.number),
            holder_name=account.holder_name,
            simulated=account.provider == SIMULATOR,
            starts_at=account.starts_at if waits else None,
        )


class Bank(BaseModel):
    code: str
    name: str


class PayoutAccountPage(BaseModel):
    account: PayoutAccountView | None
    # The one that takes over later
    change: PayoutAccountView | None
    # To choose from. The wallets are the same as those customers pay with
    banks: list[Bank]


class PayoutView(BaseModel):
    id: uuid.UUID
    # Pesewas: amount = sales - fees - refunds - held_back + released + left_over
    amount: int
    sales: int
    fees: int
    refunds: int
    held_back: int
    released: int
    left_over: int
    status: PayoutStatus
    failure_reason: PayoutFailure | None
    payday: date | None
    created_at: datetime
    completed_at: datetime | None
    # Where it was sent, which may no longer be the shop's account
    institution_name: str
    number: str
    simulated: bool

    @classmethod
    def of(cls, payout: Payout, account: PayoutAccount) -> "PayoutView":
        return cls(
            **payout.model_dump(
                exclude={"merchant_id", "account_id", "provider", "next_check_at"}
            ),
            institution_name=INSTITUTIONS[account.institution],
            number=hidden_number(account.institution, account.number),
            simulated=payout.provider == SIMULATOR,
        )


class PayoutPage(BaseModel):
    payouts: list[PayoutView]
    # Send this as "before" to get the next page
    next: uuid.UUID | None


class FailedPayout(BaseModel):
    amount: int
    reason: PayoutFailure


class Release(BaseModel):
    day: date
    amount: int


class Hold(BaseModel):
    """What is held for a new shop, and why"""

    amount: int
    # The first payday each part can go out on
    releases: list[Release]
    percent: int
    days: int
    new_shop_days: int


class NextPayout(BaseModel):
    """What comes next, and what is in the way"""

    day: date
    # Pesewas ready for that day so far. Less than the smallest waits
    amount: int
    smallest: int
    # Stopped: it could not receive a payout, and the owner has to confirm it again
    account: Literal["none", "ready", "stopped"]
    # By our staff. Nothing goes out until the shop continues
    paused: bool
    # The latest payout, if it failed. Its money is in the amount again
    failed: FailedPayout | None
    hold: Hold
    # Pesewas in payouts that wait for a check
    waiting: int
