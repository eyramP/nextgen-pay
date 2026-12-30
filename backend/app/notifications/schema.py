import uuid

from pydantic import AwareDatetime, BaseModel, Field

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


class NewsLine(BaseModel):
    id: uuid.UUID
    kind: Kind
    problem: bool
    title: str
    text: str
    path: str  # the page it opens
    simulated: bool
    shop: str | None  # its name, for someone in more than one
    created_at: AwareDatetime
    new: bool


class NewsList(BaseModel):
    new: int  # stops at 100
    # Send this back once these were seen
    up_to: AwareDatetime | None
    news: list[NewsLine]
    # What came after the moment that was asked about, newest first. Stops at 10
    arrived: list[NewsLine] = []


class NewsPage(BaseModel):
    news: list[NewsLine]
    # Send the moment and id of the last line as "before" and "before_id"
    more: bool


class Seen(BaseModel):
    up_to: AwareDatetime
