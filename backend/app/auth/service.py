import uuid
from datetime import timedelta
from enum import Enum
from typing import Any

import jwt
from sqlalchemy.exc import IntegrityError
from sqlmodel import col, select, update
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.app.auth.models import AccountStatus, User, UserSession, utc_now
from backend.app.auth.schema import SignUp
from backend.app.auth.utils import (
    create_email_token,
    create_step_token,
    generate_otp,
    hash_otp,
    hash_password,
    otp_matches,
    password_fingerprint,
    read_email_token,
    read_session_token,
    read_step_token,
)
from backend.app.core.config import settings
from backend.app.core.emails import messages
from backend.app.core.errors import api_error
from backend.app.core.logging import get_logger
from backend.app.merchants.models import MerchantMember, MerchantRole
from backend.app.merchants.service import new_merchant
from backend.app.notifications.service import forget_sessions
from backend.app.staff import sessions as staff_sessions
from backend.app.staff.activity import record
from backend.app.staff.models import Event

logger = get_logger()

ACTIVATION = "activation"
PASSWORD_RESET = "password_reset"  # noqa: S105
WELCOME_HOURS = 48


class SignInStep(str, Enum):
    """What a member of our staff has done so far. Kept in a cookie, not a session"""

    PASSWORD = "gave_password"  # noqa: S105
    SET_UP = "may_set_up"  # also gave the emailed code


async def get_user_by_email(
    email: str, session: AsyncSession, lock: bool = False
) -> User | None:
    query = select(User).where(User.email == email)
    return (await session.exec(query.with_for_update() if lock else query)).first()


async def full_names(
    ids: set[uuid.UUID], session: AsyncSession
) -> dict[uuid.UUID, str]:
    rows = await session.exec(
        select(User.id, User.first_name, User.last_name).where(col(User.id).in_(ids))
    )
    return {id: f"{first} {last}" for id, first, last in rows}


def check_can_sign_in(user: User) -> None:
    if user.status == AccountStatus.PENDING:
        raise api_error(
            403, "Your account is not activated", "Use the link we emailed you"
        )
    if user.status == AccountStatus.LOCKED:
        raise api_error(403, "Your account is locked", "Please contact support")


def email_activation_link(user: User) -> None:
    token = create_email_token(
        ACTIVATION, user.id, settings.ACTIVATION_TOKEN_EXPIRATION_MINUTES
    )
    messages.send_activation_email(user.email, token)


def email_password_reset_link(user: User) -> None:
    token = _password_token(user, settings.PASSWORD_RESET_TOKEN_EXPIRATION_MINUTES)
    messages.send_password_reset_email(user.email, token)


def email_welcome_link(user: User) -> None:
    """To someone who starts working for us, and may only read it tomorrow"""
    token = _password_token(user, WELCOME_HOURS * 60)
    messages.send_welcome_email(
        user.email, user.first_name, user.staff_role.value, token, WELCOME_HOURS
    )


def _password_token(user: User, minutes: int) -> str:
    return create_email_token(
        PASSWORD_RESET,
        user.id,
        minutes,
        pwd=password_fingerprint(user.hashed_password),
    )


async def sign_up(data: SignUp, session: AsyncSession) -> None:
    """Create the person and their business.

    When the email is taken only its owner is told, by email, so sign-up never
    shows who has an account.
    """
    user = User(
        email=data.email,
        first_name=data.first_name,
        last_name=data.last_name,
        # Hashed first, so both cases take about as long
        hashed_password=hash_password(data.password.get_secret_value()),
    )
    merchant = new_merchant(data.business_name, data.kind)
    session.add_all([user, merchant])
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        existing = await get_user_by_email(data.email, session)
        if existing is None:
            raise
        if existing.status == AccountStatus.PENDING:
            email_activation_link(existing)
        else:
            messages.send_account_exists_email(existing.email)
        return

    session.add(
        MerchantMember(
            user_id=user.id, merchant_id=merchant.id, role=MerchantRole.OWNER
        )
    )
    await session.commit()
    logger.info(f"User {user.id} signed up with merchant {merchant.id}")
    email_activation_link(user)


async def activate(token: str, session: AsyncSession) -> None:
    try:
        payload = read_email_token(token, ACTIVATION)
    except jwt.InvalidTokenError:
        raise api_error(
            400, "This link is invalid or has expired", "Please request a new one"
        )
    # Changes only accounts still waiting, so an old link cannot unlock anyone
    await session.exec(
        update(User)
        .where(
            col(User.id) == uuid.UUID(payload["id"]),
            col(User.status) == AccountStatus.PENDING,
        )
        .values(status=AccountStatus.ACTIVE)
    )
    await session.commit()


async def send_login_code(user: User, session: AsyncSession) -> None:
    otp = generate_otp()
    user.otp_hash = hash_otp(otp, user.id, "login")
    user.otp_attempts = 0
    user.otp_expires_at = utc_now() + timedelta(minutes=settings.OTP_EXPIRATION_MINUTES)
    await session.commit()
    messages.send_login_otp_email(user.email, otp)


async def check_login_code(email: str, otp: str, session: AsyncSession) -> User:
    """One message for every failure, so it never shows which emails have accounts"""
    invalid_code = api_error(
        401, "Invalid or expired code", "Check the code or sign in again for a new one"
    )
    # Lock the row, so guesses sent at the same time are all counted
    result = await session.exec(
        select(User)
        .where(User.email == email)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    user = result.first()

    if (
        not user
        or not user.otp_hash
        or user.otp_expires_at is None
        or user.otp_expires_at < utc_now()
    ):
        raise invalid_code

    correct = otp_matches(otp, user.otp_hash, user.id, "login")
    user.otp_attempts += 1
    if correct or user.otp_attempts >= settings.LOGIN_ATTEMPTS:
        # Cleared before the lock is released, so a code works only once
        user.otp_hash = ""
        user.otp_expires_at = None
        user.otp_attempts = 0
    if user.staff_role and not correct:
        record(user.id, Event.CODE_FAILED, session)
    await session.commit()

    if not correct:
        raise invalid_code
    check_can_sign_in(user)
    return user


def step_token(user: User, step: SignInStep, minutes: int) -> str:
    return create_step_token(
        user.id, step.value, minutes, password_fingerprint(user.hashed_password)
    )


async def get_step_user(
    token: str | None, step: SignInStep, session: AsyncSession
) -> User:
    """Locked until the next commit. Refused once their password or role has changed"""
    start_again = api_error(401, "This took too long", "Please sign in again")
    try:
        payload = read_step_token(token or "", step.value)
    except jwt.InvalidTokenError:
        raise start_again
    result = await session.exec(
        select(User).where(User.id == uuid.UUID(payload["id"])).with_for_update()
    )
    user = result.first()
    if (
        not user
        or not user.staff_role
        or payload["pwd"] != password_fingerprint(user.hashed_password)
    ):
        raise start_again
    check_can_sign_in(user)
    return user


async def end_all_sessions(user_id: uuid.UUID, session: AsyncSession) -> None:
    """With the next commit"""
    await _revoke_sessions(session, col(UserSession.user_id) == user_id)


async def start_session(user: User, session: AsyncSession) -> uuid.UUID:
    now = utc_now()
    lifetime = (
        timedelta(hours=settings.STAFF_SESSION_HOURS)
        if user.staff_role
        else timedelta(days=settings.JWT_REFRESH_TOKEN_EXPIRATION_DAYS)
    )
    user_session = UserSession(
        user_id=user.id,
        created_at=now,
        expires_at=now + lifetime,
        used_at=now if user.staff_role else None,
    )
    session.add(user_session)
    await session.commit()
    return user_session.id


async def get_session_user(
    token: str | None, type: str, session: AsyncSession
) -> tuple[User, uuid.UUID]:
    """The user and session behind an access or refresh token"""
    signed_out = api_error(401, "You are signed out", "Please sign in again")
    if not token:
        raise signed_out
    try:
        payload = read_session_token(token, type)
    except jwt.InvalidTokenError:
        raise signed_out

    session_id = uuid.UUID(payload["sid"])
    result = await session.exec(
        select(User, UserSession)
        .join(UserSession, col(UserSession.user_id) == col(User.id))
        .where(
            UserSession.id == session_id,
            User.id == uuid.UUID(payload["id"]),
            col(UserSession.revoked_at).is_(None),
            UserSession.expires_at > utc_now(),
        )
    )
    found = result.first()
    if not found:
        raise signed_out
    user, user_session = found
    if user.staff_role and not staff_sessions.is_open(user_session):
        raise signed_out
    check_can_sign_in(user)
    return user, session_id


async def _revoke_sessions(session: AsyncSession, *conditions: Any) -> None:
    ended = await session.exec(
        update(UserSession)
        .where(col(UserSession.revoked_at).is_(None), *conditions)
        .values(revoked_at=utc_now())
        .returning(col(UserSession.id))
    )
    await forget_sessions(list(ended.scalars()), session)


async def end_session(token: str, type: str, session: AsyncSession) -> None:
    """Accepts expired tokens too, since the session can outlive the access token"""
    try:
        payload = read_session_token(token, type, allow_expired=True)
    except jwt.InvalidTokenError:
        return
    await _revoke_sessions(session, col(UserSession.id) == uuid.UUID(payload["sid"]))
    await session.commit()


async def reset_password(token: str, new_password: str, session: AsyncSession) -> None:
    invalid_link = api_error(
        400,
        "This link is invalid, has expired or was already used",
        "Please request a new one",
    )
    try:
        payload = read_email_token(token, PASSWORD_RESET)
    except jwt.InvalidTokenError:
        raise invalid_link

    # Lock the row, so the same link used twice at once works only once
    result = await session.exec(
        select(User).where(User.id == uuid.UUID(payload["id"])).with_for_update()
    )
    user = result.first()
    if not user or payload.get("pwd") != password_fingerprint(user.hashed_password):
        raise invalid_link

    user.hashed_password = hash_password(new_password)
    user.otp_hash = ""
    user.otp_expires_at = None
    await end_all_sessions(user.id, session)
    await session.commit()
    logger.info(f"Password reset for user {user.id}")
