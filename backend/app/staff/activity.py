"""The log of what our staff do, which the database refuses to change"""

import uuid

from sqlmodel.ext.asyncio.session import AsyncSession

from backend.app.staff.models import Activity, Event


def record(user_id: uuid.UUID, event: Event, session: AsyncSession) -> None:
    """Commit it together with what it is about"""
    session.add(Activity(user_id=user_id, event=event.value))
