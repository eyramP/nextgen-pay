from datetime import datetime

from pydantic import Base64Bytes, BaseModel, ConfigDict, Field, StrictStr

from backend.app.merchants.models import MerchantKind, PapersStatus, Paused


class PauseView(BaseModel):
    """For the shop's own team"""

    level: Paused
    # Only for the owner, and never when it is about fraud
    reason: str | None
    at: datetime
    # Where to write to about it
    support_email: str


class NewPapers(BaseModel):
    """Hidden when printed, so an error in the log never shows them"""

    model_config = ConfigDict(hide_input_in_errors=True)

    registration_number: StrictStr = Field(repr=False)
    tin: StrictStr = Field(repr=False)
    certificate: Base64Bytes = Field(repr=False)


class PapersView(BaseModel):
    """Without the numbers, which nobody needs to read back"""

    status: PapersStatus
    sent_at: datetime
    decided_at: datetime | None
    # Only when they were refused
    reason: str | None


class BusinessView(BaseModel):
    """For the owner"""

    # What they told us, until we have checked it
    kind: MerchantKind
    papers: PapersView | None
