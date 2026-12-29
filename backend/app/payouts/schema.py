import uuid

from pydantic import BaseModel, Field

from backend.app.payouts.institutions import INSTITUTIONS, hidden_number
from backend.app.payouts.models import PayoutAccount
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

    @classmethod
    def of(cls, account: PayoutAccount) -> "PayoutAccountView":
        return cls(
            id=account.id,
            institution_name=INSTITUTIONS[account.institution],
            number=hidden_number(account.institution, account.number),
            holder_name=account.holder_name,
            simulated=account.provider == SIMULATOR,
        )


class Bank(BaseModel):
    code: str
    name: str


class PayoutAccountPage(BaseModel):
    account: PayoutAccountView | None
    # To choose from. The wallets are the same as those customers pay with
    banks: list[Bank]
