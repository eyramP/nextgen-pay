import uuid
from typing import Annotated

from fastapi import Cookie, Depends
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.app.auth import service
from backend.app.auth.models import User
from backend.app.core.config import settings
from backend.app.core.db import get_session

DbSession = Annotated[AsyncSession, Depends(get_session)]


async def get_current_session(
    session: DbSession,
    access_token: Annotated[
        str | None, Cookie(alias=settings.COOKIE_ACCESS_NAME)
    ] = None,
) -> tuple[User, uuid.UUID]:
    return await service.get_session_user(
        access_token, settings.COOKIE_ACCESS_NAME, session
    )


CurrentSession = Annotated[tuple[User, uuid.UUID], Depends(get_current_session)]


async def get_current_user(signed_in: CurrentSession) -> User:
    return signed_in[0]


CurrentUser = Annotated[User, Depends(get_current_user)]
