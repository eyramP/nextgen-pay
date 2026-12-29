from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Depends, Request, status, Response
from sqlmodel.ext.asyncio.session import AsyncSession
from backend.app.core.db import get_session
from backend.app.core.logging import get_logger
from backend.app.auth.utils import UNKNOWN_USER_HASH, set_auth_cookies, create_jwt_token
from backend.app.core.rate_limit import clear_auth_limit, limit_auth
from backend.app.core.services.account_lockout import send_account_lockout_email
from backend.app.core.config import settings
from backend.app.auth.schema import LoginRequestSchema, OTPVerifyRequestSchema
from backend.app.api.services.user_auth import user_auth_service

logger = get_logger()
router = APIRouter(prefix="/auth")

@router.post("/login/request-otp")
async def request_login_otp(
    login_data: LoginRequestSchema,
    request: Request,
    session: AsyncSession = Depends(get_session),
):
    try:
        attempts = await limit_auth(request, "login", login_data.email)

        user = await user_auth_service.get_user_by_email(login_data.email, session)

        password_ok = await user_auth_service.verify_user_password(
            login_data.password, user.hashed_password if user else UNKNOWN_USER_HASH
        )

        if not user or not password_ok:
            if user and attempts == settings.LOGIN_ATTEMPTS:
                try:
                    await send_account_lockout_email(user.email, datetime.now(timezone.utc))
                except Exception as e:
                    logger.error(f"Failed to send lockout email: {e}")

            # The same reply for a wrong password and an unknown email
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail={
                    "status": "error",
                    "message": "Invalid credentials",
                    "action": "Please check your email and password and try again",
                }
            )

        await user_auth_service.validate_user_status(user)
        await clear_auth_limit(request, "login", login_data.email)
        await user_auth_service.generate_and_save_otp(user, session)

        return {"message": "An OTP has been sent to your email"}

    except HTTPException as http_ex:
        raise http_ex
    except Exception as e:
        logger.error(f"Failed to process login OTP request: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={"message": "failed to process login OTP request"}
        )

@router.post("/login/verify-otp", status_code=status.HTTP_200_OK)
async def verify_login_otp(
    verify_data: OTPVerifyRequestSchema,
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_session)
    ):
    try:
        await limit_auth(request, "otp", verify_data.email)

        user = await user_auth_service.verify_login_otp(
            verify_data.email,
            verify_data.otp,
            session
        )
        await clear_auth_limit(request, "otp", verify_data.email)
        session_id = await user_auth_service.start_session(user.id, session)
        access_token = create_jwt_token(user.id, session_id)
        refresh_token = create_jwt_token(
            user.id, session_id, type=settings.COOKIE_REFRESH_NAME
        )
        set_auth_cookies(response, access_token, refresh_token)

        return {
            "message": "Login successful",
            "user": {
                "email": user.email,
                "username": user.username,
                "first_name": user.first_name,
                "last_name": user.last_name,
                "full_name": user.full_name,
                "id_no": user.id_no,
                "role": user.role
            }
        }

    except HTTPException as http_ex:
        raise http_ex
    except Exception as e:
        logger.error(f"Failed to verify login OTP: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={
                "status": "error",
                "message": "failed to verify login OTP",
                "action": "Please try again later"
                }
        )