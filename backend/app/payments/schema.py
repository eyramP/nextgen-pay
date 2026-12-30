import uuid
from datetime import date, datetime
from typing import Annotated

from pydantic import (
    BaseModel,
    Field,
    StringConstraints,
    ValidationInfo,
    computed_field,
    field_validator,
)

from backend.app.core.phone import HiddenPhone, ghana_mobile
from backend.app.merchants.schema import BusinessView, PauseView
from backend.app.payments.models import (
    Channel,
    FailureReason,
    PaymentStatus,
    RefundFailure,
    RefundStatus,
    RequestStatus,
)
from backend.app.payments.periods import Period
from backend.app.payments.simulator import SIMULATOR, TestCard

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


class Shop(BaseModel):
    """All that strangers may know about a merchant"""

    code: str
    business_name: str
    # Why not is between the shop and us
    takes_payments: bool


class PublicAmountRequest(BaseModel):
    """For whoever has the link"""

    code: str
    shop: Shop
    amount: int
    note: str
    status: RequestStatus


class ReceiptRefund(BaseModel):
    amount: int
    completed_at: datetime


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
    # Only those that have arrived, newest first
    refunds: list[ReceiptRefund]
    # Something new can still happen, so it is worth hearing about
    can_change: bool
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
    # Pesewas, with refunds on their way but not failed ones
    refunded: int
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


class NewRefund(BaseModel):
    # The least depends on what is left. See refunds.py
    amount: Annotated[int, Field(strict=True, gt=0, le=10**15)]


class RefundView(BaseModel):
    """For the shop"""

    id: uuid.UUID
    amount: int
    status: RefundStatus
    failure_reason: RefundFailure | None
    created_at: datetime
    completed_at: datetime | None
    # Empty when their account is gone
    made_by: str | None
    simulated: bool


class RefundList(BaseModel):
    refunds: list[RefundView]
    # The most that can still be refunded, if the balance allows it
    refundable: int


class PaymentPage(BaseModel):
    payments: list[PaymentView]
    # Send this as "before" to get the next page
    next: uuid.UUID | None


class DaySales(BaseModel):
    day: date
    total: int


class FailedRefund(BaseModel):
    id: uuid.UUID
    payment_id: uuid.UUID
    amount: int
    failure_reason: RefundFailure
    payment_amount: int
    # Who it was for
    customer_phone: HiddenPhone | None
    card_brand: str | None
    card_last4: str | None


class Home(BaseModel):
    # What was asked for: a period or one day
    period: Period | None
    day: date | None
    # Paid payments only. Pesewas, before our fees
    total: int
    count: int
    # Refunds made in this period, whenever the payment was. Failed ones don't count
    refunded: int
    refund_count: int
    pause: PauseView | None
    # Only for the owner
    business: BusinessView | None
    # Whatever the period, and only for those who can refund
    failed_refunds: list[FailedRefund]
    # The latest in this period, also those waiting or failed
    payments: list[PaymentView]
    # From any period, so the page can tell when a new one arrives
    newest_paid: PaymentView | None
    # The calendar has nothing before this day
    first_paid_on: date | None
    today: date
    # The first day of the month in the calendar, and its days with sales
    month: date
    days: list[DaySales]


class Balance(BaseModel):
    # Pesewas we owe the merchant, after our fees
    balance: int
