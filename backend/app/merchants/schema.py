from datetime import datetime

from pydantic import BaseModel

from backend.app.merchants.models import Paused


class PauseView(BaseModel):
    """For the shop's own team"""

    level: Paused
    # Only for the owner, and never when it is about fraud
    reason: str | None
    at: datetime
    # Where to write to about it
    support_email: str
