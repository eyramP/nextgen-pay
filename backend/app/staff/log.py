"""Reading the activity log. Lines are added with activity.record"""

import uuid
from datetime import date

from sqlmodel import col, or_, select
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.app.auth.service import full_names
from backend.app.merchants.service import find_merchants
from backend.app.payments.periods import day_range
from backend.app.staff.models import Activity, Event
from backend.app.staff.schema import LogLine, LogPage, ShopName

PAGE_SIZE = 25


async def get_page(
    session: AsyncSession,
    *,
    person: uuid.UUID | None = None,
    shop: uuid.UUID | None = None,
    event: Event | None = None,
    first_day: date | None = None,
    last_day: date | None = None,
    before: int | None = None,
    limit: int = PAGE_SIZE,
) -> LogPage:
    """Newest first. What someone did, and what was done to them"""
    wanted = []
    if person:
        wanted.append(or_(Activity.user_id == person, Activity.about_user_id == person))
    if shop:
        wanted.append(Activity.merchant_id == shop)
    if event:
        wanted.append(Activity.event == event.value)
    if first_day:
        wanted.append(col(Activity.created_at) >= day_range(first_day)[0])
    if last_day and last_day < date.max:  # which has no day after it
        wanted.append(col(Activity.created_at) < day_range(last_day)[1])
    if before:
        wanted.append(col(Activity.id) < before)
    found = (
        await session.exec(
            select(Activity)
            .where(*wanted)
            .order_by(col(Activity.id).desc())
            .limit(limit + 1)
        )
    ).all()
    page = found[:limit]
    names = await full_names(
        {id for line in page for id in (line.user_id, line.about_user_id) if id},
        session,
    )
    found_shops = await find_merchants(
        {line.merchant_id for line in page if line.merchant_id}, session
    )
    shops = {
        shop.id: ShopName.model_validate(shop, from_attributes=True)
        for shop in found_shops
    }
    return LogPage(
        lines=[
            LogLine(
                id=line.id,
                at=line.created_at,
                event=line.event,
                by=names.get(line.user_id),
                about=names.get(line.about_user_id),
                shop=shops.get(line.merchant_id),
                detail=line.detail,
            )
            for line in page
        ],
        next=page[-1].id if len(found) > limit else None,
    )
