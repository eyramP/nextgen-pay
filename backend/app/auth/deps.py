from typing import Annotated

from fastapi import Cookie, Depends
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.app.auth import service
from backend.app.auth.models import User
from backend.app.core.config import settings
from backend.app.core.db import get_session

DbSession = Annotated[AsyncSession, Depends(get_session)]


async def get_current_user(
    session: DbSession,
    access_token: Annotated[
        str | None, Cookie(alias=settings.COOKIE_ACCESS_NAME)
    ] = None,
) -> User:
    user, _ = await service.get_session_user(
        access_token, settings.COOKIE_ACCESS_NAME, session
    )
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]
