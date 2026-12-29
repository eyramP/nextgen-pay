import re
import uuid
from datetime import date, datetime
from typing import Annotated

from pydantic import (
    AfterValidator,
    BaseModel,
    Field,
    StringConstraints,
    ValidationInfo,
    computed_field,
    field_validator,
)

from backend.app.payments.models import (
    Channel,
    FailureReason,
    PaymentStatus,
    RequestStatus,
)
from backend.app.payments.periods import Period
from backend.app.payments.simulator import SIMULATOR, TestCard


def ghana_mobile(value: str) -> str:
    """024 412 3456 and +233 24 412 3456 both become 233244123456.

    The network is not checked, because people keep their number when they switch.
    """
    match = re.fullmatch(r"(?:\+?233|0)([25][0-9]{8})", re.sub(r"[\s-]", "", value))
    if not match:
        raise ValueError("Enter a Ghana mobile number, like 024 412 3456")
    return "233" + match.group(1)


Pesewas = Annotated[int, Field(strict=True, ge=100)]
Note = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, max_length=140, pattern=r"^[^\x00-\x1f\x7f]*$"
    ),
]


class Payer(BaseModel):
    channel: Channel
    # For mobile money. A card is only chosen on the provider's own page
    customer_phone: Annotated[
        str | None, Field(max_length=20, validate_default=True)
    ] = None

    @field_validator("customer_phone")
    @classmethod
    def fits_the_channel(cls, value: str | None, info: ValidationInfo) -> str | None:
        if info.data.get("channel") != Channel.CARD:
            return ghana_mobile(value or "")
        if value:
            raise ValueError("Leave this out when paying by card")
        return None


class PaymentRequest(Payer):
    amount: Pesewas
    description: Note = ""


class NewAmountRequest(BaseModel):
    amount: Pesewas
    note: Note = ""


class AmountRequestView(BaseModel):
    """For the shop"""

    id: uuid.UUID
    code: str
    amount: int
    note: str
    status: RequestStatus
    created_at: datetime
    expires_at: datetime


class AmountRequestList(BaseModel):
    requests: list[AmountRequestView]
    more: bool


def hidden_phone(phone: str) -> str:
    """233244123456 becomes 024 ••• 3456"""
    return f"0{phone[3:5]} ••• {phone[-4:]}"


# Nobody outside gets a customer's whole number, not even the shop
HiddenPhone = Annotated[str, AfterValidator(hidden_phone)]


class Shop(BaseModel):
    """All that strangers may know about a merchant"""

    code: str
    business_name: str


class PublicAmountRequest(BaseModel):
    """For whoever has the link"""

    code: str
    shop: Shop
    amount: int
    note: str
    status: RequestStatus


class Receipt(BaseModel):
    """What the customer sees. Nothing here may be private to the shop, like the fee."""

    id: uuid.UUID
    shop: Shop
    # The code of the request it pays, to try again after a failure
    request: str | None
    amount: int
    channel: Channel
    customer_phone: HiddenPhone | None
    card_brand: str | None
    card_last4: str | None
    description: str
    status: PaymentStatus
    failure_reason: FailureReason | None
    created_at: datetime
    completed_at: datetime | None
    simulated: bool
    # Show the simulated phone, with Approve and Decline
    simulated_phone: bool
    # Send the customer to the simulated card company's page
    simulated_card: bool


class PhoneAnswer(BaseModel):
    approve: bool


class CardAnswer(BaseModel):
    # None when the customer cancels
    card: TestCard | None


class PaymentView(BaseModel):
    id: uuid.UUID
    amount: int
    fee: int
    channel: Channel
    customer_phone: HiddenPhone | None
    card_brand: str | None
    card_last4: str | None
    description: str
    status: PaymentStatus
    failure_reason: FailureReason | None
    created_at: datetime
    completed_at: datetime | None
    provider: str = Field(exclude=True)

    @computed_field
    @property
    def simulated(self) -> bool:
        """The app must show this wherever it shows the payment"""
        return self.provider == SIMULATOR


class PaymentPage(BaseModel):
    payments: list[PaymentView]
    # Send this as "before" to get the next page
    next: uuid.UUID | None


class DaySales(BaseModel):
    day: date
    total: int


class Home(BaseModel):
    # What was asked for: a period or one day
    period: Period | None
    day: date | None
    # Paid payments only. Pesewas, before our fees
    total: int
    count: int
    # The latest in this period, also those waiting or failed
    payments: list[PaymentView]
    # From any period, so the page can tell when a new one arrives
    newest_paid: PaymentView | None
    today: date
    # The first day of the month in the calendar, and its days with sales
    month: date
    days: list[DaySales]


class Balance(BaseModel):
    # Pesewas we owe the merchant, after our fees
    balance: int
