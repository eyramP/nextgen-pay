"""Signing in to our staff pages.

After the right password, staff need a code from an authenticator app. The first time
they set it up, and for that they also need a code we email, so that someone with only
the password can't connect a phone of their own.
"""

import base64
import secrets
import uuid

from cryptography.fernet import InvalidToken
from cryptography.hazmat.primitives.hashes import SHA1
from cryptography.hazmat.primitives.twofactor.totp import TOTP
from sqlmodel import col, delete, select, update
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.app.auth.models import StaffRole, User, UserSession, utc_now
from backend.app.auth.service import start_session
from backend.app.auth.utils import hash_otp
from backend.app.core.config import settings
from backend.app.core.encryption import decrypt, encrypt
from backend.app.core.errors import api_error
from backend.app.core.logging import get_logger
from backend.app.core.rate_limit import clear_staff_code_limit, limit_staff_codes
from backend.app.merchants.service import random_code
from backend.app.staff.activity import record
from backend.app.staff.models import Authenticator, BackupCode, Event

logger = get_logger()

BACKUP_CODES = 10
STEP = 30  # seconds. Authenticator apps expect this, 6 digits and SHA-1
BACKUP = "backup"


async def has_authenticator(user_id: uuid.UUID, session: AsyncSession) -> bool:
    authenticator = await session.get(Authenticator, user_id)
    return authenticator is not None and authenticator.confirmed_at is not None


def check_key() -> None:
    if not settings.ENCRYPTION_KEY:
        raise api_error(
            503,
            "Staff can't sign in yet",
            "Add ENCRYPTION_KEY to the private settings file, as the README says",
        )


async def new_authenticator(user: User, session: AsyncSession) -> tuple[str, str]:
    """A key for the app, and the same as a link. It counts once a code from it is right"""
    check_key()
    if await has_authenticator(user.id, session):
        raise _already_set_up()
    secret = secrets.token_bytes(20)
    await session.merge(Authenticator(user_id=user.id, secret=encrypt(secret)))
    await session.commit()
    link = _totp(secret).get_provisioning_uri(user.email, settings.SITE_NAME)
    # Some apps show a + in our name as it is
    return base64.b32encode(secret).decode(), link.replace("+", "%20")


async def confirm_authenticator(
    user: User, code: str, session: AsyncSession
) -> tuple[uuid.UUID, list[str]]:
    """Signs them in too. Returns the session and their backup codes"""
    await limit_staff_codes(user.id)
    authenticator = await session.get(Authenticator, user.id)
    if authenticator is None:
        raise api_error(409, "This wasn't started", "Please sign in again")
    if authenticator.confirmed_at:
        raise _already_set_up()
    if not _is_right(authenticator, code):
        await _refuse(user, session)
    authenticator.confirmed_at = utc_now()

    codes = [f"{random_code(4)}-{random_code(4)}" for _ in range(BACKUP_CODES)]
    await session.exec(delete(BackupCode).where(col(BackupCode.user_id) == user.id))
    session.add_all(
        BackupCode(user_id=user.id, code_hash=_hash(code, user.id)) for code in codes
    )
    return await _sign_in(user, Event.AUTHENTICATOR_SET_UP, session), codes


async def sign_in(user: User, code: str, session: AsyncSession) -> uuid.UUID:
    """With a code from the app or a backup code, by someone who gave their password"""
    await limit_staff_codes(user.id)
    authenticator = await session.get(Authenticator, user.id)
    if authenticator is None or authenticator.confirmed_at is None:
        raise api_error(401, "Your authenticator app was reset", "Please sign in again")
    if _is_right(authenticator, code):
        return await _sign_in(user, Event.SIGNED_IN, session)
    used = await session.exec(
        update(BackupCode)
        .where(
            col(BackupCode.user_id) == user.id,
            col(BackupCode.code_hash) == _hash(code, user.id),
            col(BackupCode.used_at).is_(None),
        )
        .values(used_at=utc_now())
    )
    if not used.rowcount:
        await _refuse(user, session)
    return await _sign_in(user, Event.SIGNED_IN_WITH_BACKUP_CODE, session)


async def _sign_in(user: User, event: Event, session: AsyncSession) -> uuid.UUID:
    record(user.id, event, session)
    session_id = await start_session(user, session)  # commits all of it
    await clear_staff_code_limit(user.id)
    return session_id


async def _refuse(user: User, session: AsyncSession, status: int = 401) -> None:
    record(user.id, Event.CODE_FAILED, session)
    await session.commit()
    raise api_error(
        status, "That code isn't right", "Wait for the next one and try again"
    )


async def lock_people(
    me: User,
    session_id: uuid.UUID,
    colleagues: set[uuid.UUID],
    roles: set[StaffRole],
    session: AsyncSession,
) -> dict[uuid.UUID, User]:
    """All of them, always in the same order, so nobody waits for each other"""
    result = await session.exec(
        select(User)
        .where(col(User.id).in_({me.id, *colleagues}))
        .order_by(col(User.id))
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    people = {user.id: user for user in result}
    # A colleague may have signed this person out, or changed their role, meanwhile
    ended = await session.exec(
        select(UserSession.revoked_at).where(UserSession.id == session_id)
    )
    if ended.one() or me.staff_role not in roles:
        raise api_error(401, "You are signed out", "Please sign in again")
    return people


async def use_code(user: User, code: str, session: AsyncSession) -> None:
    """For one action that a session alone isn't enough for. Lock the user before, and
    commit it together with the action. Backup codes are only for signing in."""
    await limit_staff_codes(user.id)
    authenticator = await session.get(Authenticator, user.id)
    if authenticator is None or not _is_right(authenticator, code):
        # Not 401, which would sign the person out
        await _refuse(user, session, 400)
    await clear_staff_code_limit(user.id)


def _already_set_up():
    return api_error(
        409, "Your authenticator app is already set up", "Please sign in again"
    )


def _totp(secret: bytes) -> TOTP:
    return TOTP(secret, 6, SHA1(), STEP)  # noqa: S303


def _is_right(authenticator: Authenticator, code: str) -> bool:
    """Whether it is new and from now, or from half a minute before or after.

    Needs the user locked, so one code used twice at once works only once.
    """
    try:
        totp = _totp(decrypt(authenticator.secret))
    except InvalidToken:
        logger.error(
            f"ENCRYPTION_KEY can't read the authenticator of {authenticator.user_id}"
        )
        raise api_error(
            503, "We can't check your code", "Ask an admin to reset your authenticator"
        )
    typed = code.replace(" ", "").encode()
    now = int(utc_now().timestamp()) // STEP
    for step in (now - 1, now, now + 1):
        if step > authenticator.last_step and secrets.compare_digest(
            totp.generate(step * STEP), typed
        ):
            authenticator.last_step = step
            return True
    return False


def _hash(code: str, user_id: uuid.UUID) -> str:
    """The same however it is typed"""
    plain = "".join(letter for letter in code.lower() if letter.isalnum())
    return hash_otp(plain, user_id, BACKUP)
