import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from backend.app.auth.models import StaffRole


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


class LogLine(BaseModel):
    id: int
    at: datetime
    event: str
    by: str | None  # nobody when it was done on the server
    about: str | None


class LogPage(BaseModel):
    lines: list[LogLine]
    next: int | None  # ask for what came before this one
