from pydantic import BaseModel, Field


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
