"""The log of what our staff do, which the database refuses to change"""

import re
import uuid

from sqlmodel.ext.asyncio.session import AsyncSession

from backend.app.staff.models import LONGEST_DETAIL, Activity, Event


def record(
    user_id: uuid.UUID | None,
    event: Event,
    session: AsyncSession,
    about_user_id: uuid.UUID | None = None,
    merchant_id: uuid.UUID | None = None,
    detail: str | None = None,
) -> None:
    """Commit it together with what it is about. Without a user it was done on the server"""
    session.add(
        Activity(
            user_id=user_id,
            event=event.value,
            about_user_id=about_user_id,
            merchant_id=merchant_id,
            # Hiding something can make a text longer
            detail=detail and detail[:LONGEST_DETAIL],
        )
    )


def without_private_parts(text: str, shortest: int = 9) -> str:
    """What the log may keep: no whole email, phone or account number. Numbers count from
    this many digits"""
    text = re.sub(r"(\S{0,2})\S*\s*@\s*\S*", r"\1••• (an email)", text)
    return re.sub(
        rf"\+?\d(?:[\W_]{{0,3}}\d){{{shortest - 1},}}",
        lambda number: "••• " + re.sub(r"\D", "", number[0])[-4:],
        text,
    )
