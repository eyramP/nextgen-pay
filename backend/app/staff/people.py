"""Who works for us, and helping someone who lost their phone"""

import uuid

from sqlmodel import col, delete, select
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.app.auth.models import StaffRole, User, UserSession
from backend.app.auth.service import end_all_sessions
from backend.app.core.emails import messages
from backend.app.core.errors import api_error
from backend.app.core.rate_limit import clear_staff_code_limit
from backend.app.staff import service
from backend.app.staff.activity import record
from backend.app.staff.models import Authenticator, BackupCode, Event
from backend.app.staff.schema import Person


async def list_people(session: AsyncSession) -> list[Person]:
    rows = await session.exec(
        select(User, Authenticator.confirmed_at)
        .outerjoin(Authenticator, col(Authenticator.user_id) == col(User.id))
        .where(col(User.staff_role).is_not(None))
        .order_by(col(User.first_name), col(User.last_name), col(User.email))
    )
    return [
        Person(
            id=user.id,
            name=f"{user.first_name} {user.last_name}",
            email=user.email,
            role=user.staff_role,
            has_authenticator=confirmed_at is not None,
        )
        for user, confirmed_at in rows
    ]


async def reset_colleague(
    admin: User,
    session_id: uuid.UUID,
    colleague_id: uuid.UUID,
    code: str,
    session: AsyncSession,
) -> None:
    """For someone who lost their phone"""
    if colleague_id == admin.id:
        raise api_error(
            409, "You can't reset your own authenticator", "Ask another admin"
        )
    # Both, always in the same order, so two admins can't wait for each other
    result = await session.exec(
        select(User)
        .where(col(User.id).in_([admin.id, colleague_id]))
        .order_by(col(User.id))
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    colleague = {user.id: user for user in result}.get(colleague_id)
    # A colleague may have signed this admin out, or changed their role, meanwhile
    ended = await session.exec(
        select(UserSession.revoked_at).where(UserSession.id == session_id)
    )
    if ended.one() or admin.staff_role != StaffRole.ADMIN:
        raise api_error(401, "You are signed out", "Please sign in again")
    if colleague is None or colleague.staff_role is None:
        raise api_error(404, "Not found")
    if not await service.has_authenticator(colleague.id, session):
        raise api_error(
            409, "They have no authenticator yet", "They set it up when they sign in"
        )
    await service.use_code(admin, code, session)
    await reset_authenticator(colleague, admin, session)


async def reset_authenticator(
    colleague: User, by: User | None, session: AsyncSession
) -> None:
    """They set it up again when they next sign in. By nobody means on the server"""
    await session.exec(
        delete(Authenticator).where(col(Authenticator.user_id) == colleague.id)
    )
    await session.exec(
        delete(BackupCode).where(col(BackupCode.user_id) == colleague.id)
    )
    await end_all_sessions(colleague.id, session)
    record(
        by.id if by else None,
        Event.AUTHENTICATOR_RESET,
        session,
        about_user_id=colleague.id,
    )
    await session.commit()
    await clear_staff_code_limit(colleague.id)
    messages.send_authenticator_reset_email(
        colleague.email, f"{by.first_name} {by.last_name}" if by else None
    )
