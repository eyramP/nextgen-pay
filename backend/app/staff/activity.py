"""The log of what our staff do, which the database refuses to change"""

import uuid

from sqlmodel.ext.asyncio.session import AsyncSession

from backend.app.staff.models import Activity, Event


def record(
    user_id: uuid.UUID | None,
    event: Event,
    session: AsyncSession,
    about_user_id: uuid.UUID | None = None,
) -> None:
    """Commit it together with what it is about. Without a user it was done on the server"""
    session.add(
        Activity(user_id=user_id, event=event.value, about_user_id=about_user_id)
    )
