import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import AwareDatetime

from backend.app.auth.deps import CurrentSession, CurrentUser, DbSession
from backend.app.auth.schema import Message
from backend.app.core.config import settings
from backend.app.merchants.deps import require_permission
from backend.app.merchants.models import MerchantMember
from backend.app.merchants.permissions import Permission
from backend.app.notifications import news, service
from backend.app.notifications.schema import (
    Choices,
    FirebaseConfig,
    Installation,
    KindChoice,
    NewsList,
    NewsPage,
    NotificationConfig,
    Seen,
    Switch,
)

router = APIRouter(tags=["notifications"])

# Everyone in the team. Which kinds they get depends on their role
Member = Annotated[
    MerchantMember, Depends(require_permission(Permission.VIEW_PAYMENTS))
]


@router.get("/notifications/config")
async def get_config() -> NotificationConfig:
    if not service.switched_on():
        return NotificationConfig(firebase=None)
    return NotificationConfig(
        firebase=FirebaseConfig(
            project_id=settings.FIREBASE_PROJECT_ID,
            api_key=settings.FIREBASE_API_KEY,
            app_id=settings.FIREBASE_APP_ID,
            sender_id=settings.FIREBASE_SENDER_ID,
            vapid_key=settings.FIREBASE_VAPID_KEY,
        )
    )


@router.post("/notifications/devices")
async def register_device(
    data: Installation, signed_in: CurrentSession, session: DbSession
) -> Message:
    user, session_id = signed_in
    await service.register(user.id, session_id, data.installation_id, session)
    return Message(message="Notifications are on")


@router.post("/notifications/devices/forget")
async def forget_device(
    data: Installation, user: CurrentUser, session: DbSession
) -> Message:
    await service.forget(user.id, data.installation_id, session)
    return Message(message="Notifications are off on this device")


@router.get("/notifications")
async def get_news(
    user: CurrentUser, session: DbSession, after: AwareDatetime | None = None
) -> NewsList:
    """Of all shops this person works in, as far as their role allows. A page that is
    open sends the last up_to as "after", to hear what arrived since then."""
    return await news.get_news(user.id, session, after)


@router.get("/notifications/all")
async def get_all_news(
    user: CurrentUser,
    session: DbSession,
    before: AwareDatetime | None = None,
    before_id: uuid.UUID | None = None,
) -> NewsPage:
    return await news.get_page(user.id, before, before_id, session)


@router.post("/notifications/seen")
async def see_news(data: Seen, user: CurrentUser, session: DbSession) -> NewsList:
    await news.see(user.id, data.up_to, session)
    return await news.get_news(user.id, session)


async def _choices(member: MerchantMember, session: DbSession) -> Choices:
    off = await service.switched_off(member, session)
    return Choices(
        kinds=[
            KindChoice(
                kind=kind, on=kind not in off, always_on=kind in service.ALWAYS_ON
            )
            for kind in service.kinds_for(member.role)
        ]
    )


@router.get("/merchants/{merchant_id}/notifications")
async def get_choices(member: Member, session: DbSession) -> Choices:
    return await _choices(member, session)


@router.post("/merchants/{merchant_id}/notifications")
async def switch_kind(data: Switch, member: Member, session: DbSession) -> Choices:
    await service.switch(member, data.kind, data.on, session)
    return await _choices(member, session)
