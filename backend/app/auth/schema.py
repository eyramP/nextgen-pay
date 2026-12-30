import uuid
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    EmailStr,
    Field,
    SecretStr,
    StringConstraints,
    computed_field,
)

from backend.app.auth.models import StaffRole
from backend.app.merchants.models import MerchantKind, MerchantRole
from backend.app.merchants.permissions import ROLE_PERMISSIONS, Permission

# Lower case, so Ama@example.com and ama@example.com are one account
Email = Annotated[EmailStr, Field(max_length=255), AfterValidator(str.lower)]
Password = Annotated[SecretStr, Field(min_length=8, max_length=128)]
Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)
]


class SignUp(BaseModel):
    """Only what a person may choose. Roles and status are set by the server."""

    email: Email
    password: Password
    first_name: Name
    last_name: Name
    business_name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=2, max_length=100)
    ]
    # Only what they say. It gives nothing until our staff have checked it
    kind: MerchantKind


class EmailOnly(BaseModel):
    email: Email


class Login(BaseModel):
    email: Email
    password: Annotated[SecretStr, Field(max_length=128)]


class LoginCode(BaseModel):
    email: Email
    otp: str = Field(pattern=r"^[0-9]{6}$")


class TokenOnly(BaseModel):
    token: str = Field(max_length=2048)


class PasswordReset(TokenOnly):
    new_password: Password


class Message(BaseModel):
    message: str


class NextStep(Message):
    next: Literal["email_code", "authenticator", "set_up", "done"]


class Membership(BaseModel):
    merchant_id: uuid.UUID
    # In the shop's payment link
    code: str
    business_name: str
    role: MerchantRole

    @computed_field
    @property
    def permissions(self) -> list[Permission]:
        """So the app can leave out what this person may not do"""
        return sorted(ROLE_PERMISSIONS[self.role])


class Me(BaseModel):
    id: uuid.UUID
    email: str
    first_name: str
    last_name: str
    staff_role: StaffRole | None
    merchants: list[Membership]
