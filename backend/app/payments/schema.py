import re
import uuid
from datetime import datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, Field, StringConstraints, computed_field

from backend.app.payments.models import Channel, FailureReason, PaymentStatus
from backend.app.payments.simulator import SIMULATOR


def ghana_mobile(value: str) -> str:
    """024 412 3456 and +233 24 412 3456 both become 233244123456.

    The network is not checked, because people keep their number when they switch.
    """
    match = re.fullmatch(r"(?:\+?233|0)([25][0-9]{8})", re.sub(r"[\s-]", "", value))
    if not match:
        raise ValueError("Enter a Ghana mobile number, like 024 412 3456")
    return "233" + match.group(1)


class PaymentRequest(BaseModel):
    # Pesewas
    amount: Annotated[int, Field(strict=True, ge=100)]
    channel: Channel
    customer_phone: Annotated[str, Field(max_length=20), AfterValidator(ghana_mobile)]
    description: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, max_length=140, pattern=r"^[^\x00-\x1f\x7f]*$"
        ),
    ] = ""


class PaymentView(BaseModel):
    id: uuid.UUID
    amount: int
    fee: int
    channel: Channel
    customer_phone: str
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


class Balance(BaseModel):
    # Pesewas we owe the merchant, after our fees
    balance: int
