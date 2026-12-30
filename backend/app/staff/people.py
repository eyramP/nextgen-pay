"""Who works for us, and helping someone who lost their phone"""

import uuid

from sqlmodel import col, delete, select
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.app.auth.models import StaffRole, User
from backend.app.auth.service import end_all_sessions
from backend.app.core.emails import messages
from backend.app.core.errors import api_error
from backend.app.core.rate_limit import clear_staff_code_limit
from backend.app.staff import changes, roles, service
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
            name=user.full_name,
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
    people = await service.lock_people(
        admin, session_id, {colleague_id}, {StaffRole.ADMIN}, session
    )
    colleague = people.get(colleague_id)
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
    await _forget_sign_in(colleague, session)
    record(
        by.id if by else None,
        Event.AUTHENTICATOR_RESET,
        session,
        about_user_id=colleague.id,
    )
    await session.commit()
    await clear_staff_code_limit(colleague.id)
    messages.send_authenticator_reset_email(
        colleague.email, by.full_name if by else None
    )


async def _forget_sign_in(colleague: User, session: AsyncSession) -> None:
    for table in (Authenticator, BackupCode):
        await session.exec(delete(table).where(col(table.user_id) == colleague.id))
    await end_all_sessions(colleague.id, session)


async def remove_colleague(
    admin: User,
    session_id: uuid.UUID,
    colleague_id: uuid.UUID,
    code: str,
    session: AsyncSession,
) -> None:
    """At once, by one admin. Their account stays, because the log names them"""
    if colleague_id == admin.id:
        raise api_error(409, "You can't remove yourself", "Ask another admin")
    await roles.lock_roles(session)
    people = await service.lock_people(
        admin, session_id, {colleague_id}, {StaffRole.ADMIN}, session
    )
    colleague = people.get(colleague_id)
    if colleague is None or colleague.staff_role is None:
        raise api_error(404, "Not found")
    await roles.check_admins_stay(colleague, session)
    await service.use_code(admin, code, session)
    was, colleague.staff_role = colleague.staff_role, None
    await changes.end_those_of(colleague, session)
    await changes.end_those_about(colleague, session)
    await _forget_sign_in(colleague, session)
    record(
        admin.id,
        Event.STAFF_REMOVED,
        session,
        about_user_id=colleague.id,
        detail=f"Was {was.value}",
    )
    await session.commit()
