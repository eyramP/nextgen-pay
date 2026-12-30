import hashlib
import hmac
import secrets
import uuid
from datetime import timedelta
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Response

from backend.app.auth.models import utc_now
from backend.app.core.config import settings

_ph = PasswordHasher()

# How far a member of our staff is with signing in
STEP_COOKIE = "sign_in_step"


def hash_password(password: str) -> str:
    return _ph.hash(password)


def verify_password(password: str, hashed_password: str) -> bool:
    try:
        return _ph.verify(hashed_password, password)
    except VerifyMismatchError:
        return False


# Checked when an email is unknown, so the reply takes as long as for a known one
UNKNOWN_USER_HASH = _ph.hash(secrets.token_hex(16))


def generate_otp() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def hash_otp(otp: str, user_id: uuid.UUID, purpose: str) -> str:
    """The purpose is part of the hash, so a sign-in code cannot approve anything else"""
    message = f"{purpose}:{user_id}:{otp}".encode()
    return hmac.new(settings.SIGNING_KEY.encode(), message, hashlib.sha256).hexdigest()


def otp_matches(otp: str, otp_hash: str, user_id: uuid.UUID, purpose: str) -> bool:
    return hmac.compare_digest(hash_otp(otp, user_id, purpose), otp_hash)


def password_fingerprint(hashed_password: str) -> str:
    """Changes with the password, so a reset link works only once"""
    return hashlib.sha256(hashed_password.encode()).hexdigest()


def _encode(key: str, lifetime: timedelta, **claims: Any) -> str:
    now = utc_now()
    return jwt.encode(
        {**claims, "iat": now, "exp": now + lifetime},
        key,
        algorithm=settings.JWT_ALGORITHM,
    )


def _decode(token: str, key: str, type: str, **options: Any) -> dict[str, Any]:
    """Raises jwt.InvalidTokenError for anything wrong, including the wrong type"""
    payload = jwt.decode(
        token, key, algorithms=[settings.JWT_ALGORITHM], options=options
    )
    if payload.get("type") != type:
        raise jwt.InvalidTokenError("Wrong token type")
    return payload


def create_email_token(
    type: str, user_id: uuid.UUID, minutes: int, **claims: Any
) -> str:
    """For links we send by email"""
    return _encode(
        settings.JWT_SECRET_KEY,
        timedelta(minutes=minutes),
        id=str(user_id),
        type=type,
        **claims,
    )


def read_email_token(token: str, type: str) -> dict[str, Any]:
    return _decode(token, settings.JWT_SECRET_KEY, type)


def create_session_token(user_id: uuid.UUID, session_id: uuid.UUID, type: str) -> str:
    lifetime = (
        timedelta(minutes=settings.JWT_ACCESS_TOKEN_EXPIRATION_MINUTES)
        if type == settings.COOKIE_ACCESS_NAME
        else timedelta(days=settings.JWT_REFRESH_TOKEN_EXPIRATION_DAYS)
    )
    return _encode(
        settings.SIGNING_KEY, lifetime, id=str(user_id), sid=str(session_id), type=type
    )


def read_session_token(token: str, type: str, allow_expired: bool = False) -> dict:
    return _decode(token, settings.SIGNING_KEY, type, verify_exp=not allow_expired)


def create_step_token(user_id: uuid.UUID, step: str, minutes: int, pwd: str) -> str:
    """Shows how far someone is with signing in"""
    lifetime = timedelta(minutes=minutes)
    return _encode(settings.SIGNING_KEY, lifetime, id=str(user_id), type=step, pwd=pwd)


def read_step_token(token: str, step: str) -> dict[str, Any]:
    return _decode(token, settings.SIGNING_KEY, step)


def _set_cookie(response: Response, name: str, value: str, max_age: int) -> None:
    response.set_cookie(
        name,
        value,
        max_age=max_age,
        path=settings.COOKIE_PATH,
        secure=settings.COOKIE_SECURE,
        httponly=True,
        samesite=settings.COOKIE_SAMESITE,
    )


def set_access_cookie(
    response: Response, user_id: uuid.UUID, session_id: uuid.UUID
) -> None:
    name = settings.COOKIE_ACCESS_NAME
    _set_cookie(
        response,
        name,
        create_session_token(user_id, session_id, name),
        settings.JWT_ACCESS_TOKEN_EXPIRATION_MINUTES * 60,
    )


def set_refresh_cookie(
    response: Response, user_id: uuid.UUID, session_id: uuid.UUID
) -> None:
    name = settings.COOKIE_REFRESH_NAME
    _set_cookie(
        response,
        name,
        create_session_token(user_id, session_id, name),
        settings.JWT_REFRESH_TOKEN_EXPIRATION_DAYS * 24 * 60 * 60,
    )


def set_step_cookie(response: Response, token: str, minutes: int) -> None:
    _set_cookie(response, STEP_COOKIE, token, minutes * 60)


def delete_step_cookie(response: Response) -> None:
    _delete_cookie(response, STEP_COOKIE)


def delete_auth_cookies(response: Response) -> None:
    for name in (settings.COOKIE_ACCESS_NAME, settings.COOKIE_REFRESH_NAME):
        _delete_cookie(response, name)


def _delete_cookie(response: Response, name: str) -> None:
    response.delete_cookie(
        name,
        path=settings.COOKIE_PATH,
        secure=settings.COOKIE_SECURE,
        httponly=True,
        samesite=settings.COOKIE_SAMESITE,
    )
