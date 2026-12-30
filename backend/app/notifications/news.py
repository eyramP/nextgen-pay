"""The list behind the bell: what happened in someone's shops, and what is new to them"""

import uuid
from datetime import datetime, timedelta

from sqlalchemy import Row, and_, func, or_, true
from sqlalchemy.dialects.postgresql import insert
from sqlmodel import col, delete, select
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.app.auth.models import utc_now
from backend.app.core.config import settings
from backend.app.core.db import async_session
from backend.app.core.money import cedis
from backend.app.merchants.models import Merchant, MerchantMember, MerchantRole
from backend.app.notifications.models import NewsItem, NewsSeen
from backend.app.notifications.schema import NewsLine, NewsList
from backend.app.notifications.service import NEWS, Event, kinds_for

LATEST = 10
MOST_COUNTED = 100
# Two that are saved at once can finish in the other order. After this long the earlier
# one is there too, so seeing the later one never hides it
SETTLES = timedelta(seconds=1)


async def get_news(user_id: uuid.UUID, session: AsyncSession) -> NewsList:
    """Who may see what is looked up each time, because roles and teams change"""
    shops = MerchantMember.user_id == user_id
    theirs = and_(
        NewsItem.merchant_id == MerchantMember.merchant_id,
        col(NewsItem.created_at) >= col(MerchantMember.created_at),
        col(NewsItem.created_at) <= utc_now() - SETTLES,
        or_(
            *(
                and_(
                    MerchantMember.role == role,
                    col(NewsItem.event).in_(_events_for(role)),
                )
                for role in MerchantRole
            )
        ),
    )
    # The latest of each shop first, so a long history doesn't slow this down
    latest = (
        select(NewsItem)
        .where(theirs)
        .order_by(col(NewsItem.created_at).desc())
        .limit(LATEST)
        .correlate(MerchantMember)
        .lateral()
    )
    how_many_shops = select(func.count(col(MerchantMember.id))).where(shops)
    rows = (
        await session.exec(
            select(
                latest,
                Merchant.business_name,
                how_many_shops.correlate(None).scalar_subquery().label("shops"),
            )
            .select_from(MerchantMember)
            .join(Merchant, col(Merchant.id) == col(MerchantMember.merchant_id))
            .join(latest, true())
            .where(shops)
            .order_by(latest.c.created_at.desc())
            .limit(LATEST)
        )
    ).all()
    if not rows:
        return NewsList(new=0, up_to=None, news=[])

    seen = await session.get(NewsSeen, user_id)
    new = select(NewsItem.id).join(MerchantMember, theirs).where(shops)
    if seen:
        new = new.where(col(NewsItem.created_at) > seen.up_to)
    counted = select(func.count()).select_from(new.limit(MOST_COUNTED).subquery())
    return NewsList(
        new=(await session.exec(counted)).one(),
        up_to=rows[0].created_at,
        news=[_line(row, seen) for row in rows],
    )


def _line(row: Row, seen: NewsSeen | None) -> NewsLine:
    news = NEWS[Event(row.event)]
    return NewsLine(
        id=row.id,
        title=news.title.format(amount=cedis(row.amount)),
        text=news.body,
        path=news.path,
        simulated=row.simulated,
        shop=row.business_name if row.shops > 1 else None,
        created_at=row.created_at,
        new=seen is None or row.created_at > seen.up_to,
    )


def _events_for(role: MerchantRole) -> list[str]:
    kinds = kinds_for(role)
    return [event.value for event, news in NEWS.items() if news.kind in kinds]


async def see(user_id: uuid.UUID, up_to: datetime, session: AsyncSession) -> None:
    """Never goes back, because an old page can still be open somewhere"""
    up_to = min(up_to, utc_now() - SETTLES)
    new = insert(NewsSeen).values(user_id=user_id, up_to=up_to)
    await session.exec(
        new.on_conflict_do_update(
            index_elements=["user_id"],
            set_={"up_to": func.greatest(NewsSeen.up_to, new.excluded.up_to)},
        )
    )
    await session.commit()


async def forget_old_news() -> None:
    oldest = utc_now() - timedelta(days=settings.KEEP_NEWS_DAYS)
    async with async_session() as session:
        await session.exec(delete(NewsItem).where(col(NewsItem.created_at) < oldest))
        await session.commit()
