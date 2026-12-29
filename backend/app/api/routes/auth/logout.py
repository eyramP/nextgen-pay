from fastapi import APIRouter, Cookie, Depends, Response, status, HTTPException
from sqlmodel.ext.asyncio.session import AsyncSession
from backend.app.api.services.user_auth import user_auth_service
from backend.app.auth.utils import delete_auth_cookies
from backend.app.core.config import settings
from backend.app.core.db import get_session
from backend.app.core.logging import get_logger

logger = get_logger()

router = APIRouter(prefix="/auth")

@router.post("/logout", status_code=status.HTTP_200_OK)
async def logout(
    response: Response,
    session: AsyncSession = Depends(get_session),
    access_token: str | None = Cookie(None, alias=settings.COOKIE_ACCESS_NAME),
    refresh_token: str | None = Cookie(None, alias=settings.COOKIE_REFRESH_NAME),
) -> dict:
    try:
        for token in (refresh_token, access_token):
            if token:
                await user_auth_service.end_session(token, session)
        delete_auth_cookies(response)
        logger.info("User logged out successfully")
        return {"message": "Logged successfully"}
    except Exception as e:
        logger.error(f"Failed to log out user: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={
                "status": "error",
                "message": "Failed to logout user",
                "action": "Please try again later"
            }
        )
