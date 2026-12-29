from pydantic import BaseModel, Field

from backend.app.notifications.models import Kind


class FirebaseConfig(BaseModel):
    """What the browser needs. All of it is public"""

    project_id: str
    api_key: str
    app_id: str
    sender_id: str
    vapid_key: str


class NotificationConfig(BaseModel):
    # Empty when notifications are not switched on
    firebase: FirebaseConfig | None


class Installation(BaseModel):
    # Firebase's own form may change, so only roughly checked
    installation_id: str = Field(
        min_length=10, max_length=255, pattern=r"^[\x21-\x7e]+$"
    )


class KindChoice(BaseModel):
    kind: Kind
    on: bool
    always_on: bool


class Choices(BaseModel):
    # Only those for this person's role
    kinds: list[KindChoice]


class Switch(BaseModel):
    kind: Kind
    on: bool
