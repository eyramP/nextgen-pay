import asyncio
import jwt
import uuid
from fastapi import HTTPException, status
from sqlmodel import col, select, update
from sqlmodel.ext.asyncio.session import AsyncSession
from backend.app.auth.models import User, UserSession
from backend.app.auth.schema import AccountStatusSchema, RoleChoicesSchema, UserCreateSchema
from backend.app.auth.utils import (
    generate_password_hash,
    generate_username,
    verify_passowrd,
    create_activation_token,
    generate_otp,
    hash_otp,
    hash_security_answer,
    otp_matches,
    password_fingerprint,
)
from datetime import datetime, timedelta, timezone
from backend.app.core.services.activation_email import send_activation_email
from backend.app.core.config import settings
from backend.app.core.logging import get_logger
from backend.app.core.services.login_otp import send_login_otp_email

logger = get_logger()


class UserAuthService:
    async def get_user_by_email(
        self,
        email: str,
        session: AsyncSession,
        include_inactive: bool = False
    ) -> User | None:
        statement = select(User).where(User.email == email)

        if not include_inactive:
            statement = statement.where(User.is_active)
        # session refers to the database session
        result = await session.exec(statement)
        user = result.first()
        return user

    async def get_user_by_id_no(
            self,
            id_no: int,
            session: AsyncSession,
            include_inactive: bool = False
    ) -> User | None:
        statement = select(User).where(User.id_no == id_no)

        if not include_inactive:
            statement = statement.where(User.is_active)
        # session refers to the database session
        result = await session.exec(statement)
        user = result.first()
        return user

    async def get_user_by_id(
            self,
            id: uuid.UUID,
            session: AsyncSession,
            include_inactive: bool = False
    ) -> User | None:
        statement = select(User).where(User.id == id)

        if not include_inactive:
            statement = statement.where(User.is_active)
        result = await session.exec(statement)
        user = result.first()

        return user

    async def check_user_email_exists(self, email: str, session: AsyncSession) -> bool:
        user = await self.get_user_by_email(email, session, include_inactive=True)
        return bool(user)

    async def check_user_id_no_exists(self, id_no: int, session: AsyncSession) -> bool:
        user = await self.get_user_by_id_no(id_no, session, include_inactive=True)
        return bool(user)

    async def verify_user_password(self, plain_password: str, hashed_password: str) -> bool:
        return verify_passowrd(plain_password, hashed_password)

    async def reset_user_state(
            self,
            user: User,
            session: AsyncSession,
            *,
            clear_otp: bool = True,
            log_action: bool = True
    ) -> None:
        previous_status = user.account_status

        user.failed_login_attempts = 0
        user.last_failed_login = None

        if clear_otp:
            user.otp_hash = ""
            user.otp_expiry_time = None

        await session.commit()

        await session.refresh(user)

        if log_action and previous_status != user.account_status:
            logger.info(
                f"User {user.email}state reset: {previous_status} -> {user.account_status}"
            )

    async def validate_user_status(self, user: User) -> None:
        if not user.is_active:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={
                    "status": "error",
                    "message": "Your account is not activated",
                    "action": "Please activate your account"
                }
            )

        if user.account_status == AccountStatusSchema.LOCKED:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={
                    "status": "error",
                    "message": "Your account is locked",
                    "action": "Please contact support"
                }
            )

        if user.account_status == AccountStatusSchema.INACTIVE:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={
                    "status": "error",
                    "message": "Your account is inactive",
                    "action": "Please activate your account"
                }
            )

    async def generate_and_save_otp(
            self,
            user: User,
            session: AsyncSession
        ) -> tuple[bool, str]:
        try:
            otp = generate_otp()
            user.otp_hash = hash_otp(otp, user.id, "login")
            user.failed_login_attempts = 0

            user.otp_expiry_time = datetime.now(timezone.utc) + timedelta(minutes=settings.OTP_EXPIRATION_MINUTES)

            await session.commit()
            await session.refresh(user)

            for attempt in range(3):
                try:
                    await send_login_otp_email(user.email, otp)
                    logger.info(f"OTP sent to user {user.email} successfuly")
                    return True, otp
                except Exception as e:
                    logger.error(f"Failed to send otp email {attempt +1}: {e}")
                    if attempt == 2:
                        user.otp_hash = ""
                        user.otp_expiry_time = None
                        await session.commit()
                        await session.refresh(user)
                        return False, ""

                    await asyncio.sleep(2**attempt)
            return False, ""


        except Exception as e:
            logger.error(f"Failed to generate and save OTP: {e}")

            user.otp_hash = ""
            user.otp_expiry_time = None
            await session.commit()
            await session.refresh(user)

            return False, ""

    async def create_user(
        self,
        user_data: UserCreateSchema,
        session: AsyncSession,
        ) -> User:
        user_data_dict = user_data.model_dump(
            exclude={"confirm_password"}
        )

        password = user_data_dict.pop("password")
        security_answer = user_data_dict.pop("security_answer")

        new_user = User(
            username=generate_username(),
            hashed_password=generate_password_hash(password),
            hashed_security_answer=hash_security_answer(security_answer),
            is_active=False,
            account_status=AccountStatusSchema.PENDING,
            role=RoleChoicesSchema.CUSTOMER,
            is_superuser=False,
            **user_data_dict
        )

        session.add(new_user)
        await session.commit()
        await session.refresh(new_user)

        activation_token = create_activation_token(new_user.id)
        try:
            await send_activation_email(new_user.email, activation_token)
            logger.info(f"Activation email sent to {new_user.email}")
        except Exception as e:
            logger.error(f"Failed to send activation to {new_user.email}: {e}")
            raise

        return new_user

    async def activate_user_account(
            self,
            token: str,
            session: AsyncSession,
    ) -> User:
        try:
            payload = jwt.decode(
                token,
                settings.JWT_SECRET_KEY,
                algorithms=[settings.JWT_ALGORITHM]
            )

            if payload.get("type") != "activation":
                raise ValueError("Invalid token type")

            user_id = uuid.UUID(payload["id"])
            user = await self.get_user_by_id(user_id, session, include_inactive=True)

            if not user:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail={
                        "status": "error",
                        "message": "User not found",
                    }
                )

            if user.is_active:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail={
                        "status": "error",
                        "message": "User alrady activated",
                    }
                )
            await self.reset_user_state(user, session, clear_otp=True, log_action=True)

            user.is_active = True
            user.account_status = AccountStatusSchema.ACTIVE

            await session.commit()
            await session.refresh(user)

            return user

        except jwt.ExpiredSignatureError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={
                    "status": "error",
                    "message": "Activation token expired",
                }
            )

        except jwt.InvalidTokenError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={
                    "status": "error",
                    "message": "Invalid activation token",
                }
            )

        except HTTPException as http_ex:
            raise http_ex

        except Exception as e:
            logger.error(f"Failed to activate user account: {e}")
            raise

    async def verify_login_otp(
            self,
            email: str,
            otp: str,
            session: AsyncSession
        ) -> User:
        """One message for every failure, so it never shows which emails have accounts"""
        invalid_code = HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "status": "error",
                "message": "Invalid or expired OTP",
                "action": "Please check your OTP or request a new one"
            }
        )
        try:
            # Lock the row, so guesses sent at the same time are all counted
            result = await session.exec(
                select(User)
                .where(User.email == email, User.is_active)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
            user = result.first()

            if (
                not user
                or not user.otp_hash
                or user.otp_expiry_time is None
                or user.otp_expiry_time < datetime.now(timezone.utc)
            ):
                raise invalid_code

            if not otp_matches(otp, user.otp_hash, user.id, "login"):
                user.failed_login_attempts += 1
                user.last_failed_login = datetime.now(timezone.utc)
                if user.failed_login_attempts >= settings.LOGIN_ATTEMPTS:
                    user.otp_hash = ""
                    user.otp_expiry_time = None
                    logger.warning(f"OTP cancelled after too many wrong codes for user {user.id}")
                await session.commit()
                raise invalid_code

            await self.validate_user_status(user)

            # Clears the code before the lock is released, so it works only once
            await self.reset_user_state(user, session, clear_otp=True)
            return user

        except HTTPException:
            await session.rollback()
            raise
        except Exception as e:
            await session.rollback()
            logger.error(f"Error during OTP verification {e}")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail={
                    "status": "error",
                    "message": "Failed to verify OTP",
                    "action": "Please try again later"
                }
            )

    async def start_session(self, user_id: uuid.UUID, session: AsyncSession) -> uuid.UUID:
        user_session = UserSession(
            user_id=user_id,
            expires_at=datetime.now(timezone.utc)
            + timedelta(days=settings.JWT_REFRESH_TOKEN_EXPIRATION_DAYS),
        )
        session.add(user_session)
        await session.commit()
        return user_session.id

    async def is_session_active(self, payload: dict, session: AsyncSession) -> bool:
        """Tokens from before sessions existed have no sid, so they are refused"""
        if not payload.get("sid"):
            return False
        result = await session.exec(
            select(UserSession.id).where(
                UserSession.id == uuid.UUID(payload["sid"]),
                UserSession.user_id == uuid.UUID(payload["id"]),
                col(UserSession.revoked_at).is_(None),
                UserSession.expires_at > datetime.now(timezone.utc),
            )
        )
        return result.first() is not None

    async def end_session(self, token: str, session: AsyncSession) -> None:
        """Accepts expired tokens too, since the session can outlive the access token"""
        try:
            payload = jwt.decode(
                token,
                settings.SIGNING_KEY,
                algorithms=[settings.JWT_ALGORITHM],
                options={"verify_exp": False},
            )
        except jwt.InvalidTokenError:
            return
        if not payload.get("sid"):
            return
        await session.exec(
            update(UserSession)
            .where(
                col(UserSession.id) == uuid.UUID(payload["sid"]),
                col(UserSession.revoked_at).is_(None),
            )
            .values(revoked_at=datetime.now(timezone.utc))
        )
        await session.commit()

    async def reset_password(
            self,
            token: str,
            new_password: str,
            session: AsyncSession
    ) -> None:
        try:
            payload = jwt.decode(
                token,
                settings.JWT_SECRET_KEY,
                algorithms=[settings.JWT_ALGORITHM]
            )
            if payload.get("type") != "password_reset":
                raise ValueError("Invalid reset token")

            user_id = uuid.UUID(payload["id"])
            # Lock the row, so the same link used twice at once works only once
            result = await session.exec(
                select(User).where(User.id == user_id).with_for_update()
            )
            user = result.first()

            if not user or payload.get("pwd") != password_fingerprint(user.hashed_password):
                raise ValueError("Password reset link is invalid or already used")

            user.hashed_password = generate_password_hash(new_password)
            user.failed_login_attempts = 0
            user.last_failed_login = None
            user.otp_hash = ""
            user.otp_expiry_time = None

            # Sign out every device
            await session.exec(
                update(UserSession)
                .where(
                    col(UserSession.user_id) == user_id,
                    col(UserSession.revoked_at).is_(None),
                )
                .values(revoked_at=datetime.now(timezone.utc))
            )
            await session.commit()
            await session.refresh(user)
            logger.info(f"Password reset successful for user {user.email}")

        except jwt.ExpiredSignatureError:
            raise ValueError("Password reset token expired")
        except jwt.InvalidTokenError:
            raise ValueError("Invalid password reset token")
        except Exception as e:
            logger.error(f"Failed to reset password: {e}")
            raise


user_auth_service = UserAuthService()






