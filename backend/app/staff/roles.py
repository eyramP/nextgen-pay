"""Who works for us, and as what. Nothing here commits.

Lock the roles first, then the people. Otherwise two admins could remove each other at
once, and nobody would be left to approve anything.
"""

import secrets

from sqlalchemy.exc import IntegrityError
from sqlmodel import col, func, select
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.app.auth.models import AccountStatus, StaffRole, User
from backend.app.auth.service import end_all_sessions, get_user_by_email
from backend.app.auth.utils import hash_password
from backend.app.core.background import Lock
from backend.app.core.errors import api_error
from backend.app.merchants.models import MerchantMember
from backend.app.staff.models import Authenticator

# So an admin who loses their phone, or has to leave, always has another one
FEWEST_ADMINS = 2


async def lock_roles(session: AsyncSession) -> None:
    await session.exec(select(func.pg_advisory_xact_lock(Lock.STAFF_ROLES.value)))


async def count_admins(session: AsyncSession) -> int:
    return len(await _admins(session))


async def _admins(session: AsyncSession) -> dict:
    """Each admin, and whether they have an authenticator"""
    rows = await session.exec(
        select(User.id, Authenticator.confirmed_at)
        .outerjoin(Authenticator, col(Authenticator.user_id) == col(User.id))
        .where(User.staff_role == StaffRole.ADMIN)
    )
    return {id: confirmed_at is not None for id, confirmed_at in rows}


async def check_admins_stay(colleague: User, session: AsyncSession) -> None:
    """Without this one there must still be two. Someone who never set up their
    authenticator can't approve anything, so they don't replace one who can"""
    admins = await _admins(session)
    can_approve = admins.pop(colleague.id, None)
    if can_approve is None:
        return
    left = sum(admins.values()) if can_approve else len(admins)
    if left < FEWEST_ADMINS:
        raise api_error(
            409,
            "There must always be two admins who can sign in",
            "Add another admin first",
        )


async def find_free(email: str, session: AsyncSession) -> User | None:
    """An account that someone who left us still has. Refuses emails that are in use"""
    user = await get_user_by_email(email, session)
    if user is None:
        return None
    if user.staff_role:
        raise api_error(409, "They work here already", "Change their role instead")
    in_a_shop = await session.exec(
        select(MerchantMember.id).where(col(MerchantMember.user_id) == user.id)
    )
    if in_a_shop.first():
        raise api_error(
            409,
            "This email belongs to a shop's team",
            "Our staff need a separate account, with another email",
        )
    return user


async def add_colleague(
    email: str, first_name: str, last_name: str, role: StaffRole, session: AsyncSession
) -> User:
    """Email them a link afterwards, because nobody knows this password. Theirs from
    before doesn't count, as it may not even be theirs"""
    user = await find_free(email, session) or User(
        email=email, first_name="", last_name="", hashed_password=""
    )
    user.first_name = first_name
    user.last_name = last_name
    user.hashed_password = hash_password(secrets.token_hex(32))
    user.status = AccountStatus.ACTIVE
    user.staff_role = role
    user.otp_hash = ""  # of a sign-in that had only begun
    session.add(user)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise api_error(409, "Someone just signed up with this email", "Try again")
    # They may have signed in without an authenticator app
    await end_all_sessions(user.id, session)
    return user
