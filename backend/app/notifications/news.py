"""The list behind the bell: what happened in someone's shops, and what is new to them"""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import ColumnElement, Row, and_, func, or_, true, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlmodel import col, delete, select
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.app.auth.models import utc_now
from backend.app.core.config import settings
from backend.app.core.db import async_session
from backend.app.core.money import cedis
from backend.app.merchants.models import Merchant, MerchantMember, MerchantRole
from backend.app.notifications.models import NewsItem, NewsSeen
from backend.app.notifications.schema import NewsLine, NewsList, NewsPage
from backend.app.notifications.service import (
    NEWS,
    PROBLEMS,
    Event,
    kinds_for,
    page_of,
)

LATEST = 10
PAGE_SIZE = 25
MOST_COUNTED = 100
# Two that are saved at once can finish in the other order. After this long the earlier
# one is there too, so seeing the later one never hides it
SETTLES = timedelta(seconds=1)


async def get_news(
    user_id: uuid.UUID, session: AsyncSession, after: datetime | None = None
) -> NewsList:
    """The latest, with problems this person hasn't seen yet before the rest"""
    latest = await _latest(user_id, session)
    if not latest:
        return NewsList(new=0, up_to=None, news=[])

    seen = await _seen_until(user_id, session)
    unseen = col(NewsItem.created_at) > seen
    new = 0
    first: list[Row] = []
    if latest[0].created_at > seen:
        counted = (
            select(NewsItem.id)
            .join(MerchantMember, _visible())
            .where(MerchantMember.user_id == user_id, unseen)
            .limit(MOST_COUNTED)
        )
        new = (
            await session.exec(select(func.count()).select_from(counted.subquery()))
        ).one()
        # Also those that are older than the latest
        first = await _latest(user_id, session, unseen, _is_one_of(PROBLEMS))
    arrived: list[Row] = []
    if after and latest[0].created_at > after:
        # Asked apart, because older problems can take all the places above
        arrived = await _latest(user_id, session, col(NewsItem.created_at) > after)
    ids = {row.id for row in first}
    rows = first + [row for row in latest if row.id not in ids]
    return NewsList(
        new=new,
        up_to=latest[0].created_at,
        news=[_line(row, seen) for row in rows[:LATEST]],
        arrived=[_line(row, seen) for row in arrived],
    )


async def get_page(
    user_id: uuid.UUID,
    before: datetime | None,
    before_id: uuid.UUID | None,
    session: AsyncSession,
) -> NewsPage:
    """Everything, only in order of time. Continues after the last line of the page
    before, so nobody misses one or sees one twice while new ones arrive."""
    older = []
    if before and before_id:
        older.append(
            tuple_(col(NewsItem.created_at), col(NewsItem.id))
            < tuple_(before, before_id)
        )
    rows = await _latest(user_id, session, *older, limit=PAGE_SIZE + 1)
    seen = await _seen_until(user_id, session)
    return NewsPage(
        news=[_line(row, seen) for row in rows[:PAGE_SIZE]],
        more=len(rows) > PAGE_SIZE,
    )


async def _seen_until(user_id: uuid.UUID, session: AsyncSession) -> datetime:
    saved = await session.get(NewsSeen, user_id)
    return saved.up_to if saved else datetime.min.replace(tzinfo=UTC)


def _is_one_of(events: list[Event]) -> ColumnElement[bool]:
    return col(NewsItem.event).in_([event.value for event in events])


def _visible() -> ColumnElement[bool]:
    """To a member. Looked up each time, because roles and teams change"""
    return and_(
        NewsItem.merchant_id == MerchantMember.merchant_id,
        col(NewsItem.created_at) >= col(MerchantMember.created_at),
        col(NewsItem.created_at) <= utc_now() - SETTLES,
        or_(
            *(
                and_(MerchantMember.role == role, _is_one_of(_events_for(role)))
                for role in MerchantRole
            )
        ),
    )


async def _latest(
    user_id: uuid.UUID,
    session: AsyncSession,
    *only: ColumnElement[bool],
    limit: int = LATEST,
) -> list[Row]:
    shops = MerchantMember.user_id == user_id
    # Of each shop first, so a long history doesn't slow this down
    latest = (
        select(NewsItem)
        .where(_visible(), *only)
        .order_by(col(NewsItem.created_at).desc(), col(NewsItem.id).desc())
        .limit(limit)
        .correlate(MerchantMember)
        .lateral()
    )
    how_many_shops = select(func.count(col(MerchantMember.id))).where(shops)
    rows = await session.exec(
        select(
            latest,
            Merchant.business_name,
            how_many_shops.correlate(None).scalar_subquery().label("shops"),
        )
        .select_from(MerchantMember)
        .join(Merchant, col(Merchant.id) == col(MerchantMember.merchant_id))
        .join(latest, true())
        .where(shops)
        .order_by(latest.c.created_at.desc(), latest.c.id.desc())
        .limit(limit)
    )
    return list(rows.all())


def _line(row: Row, seen: datetime) -> NewsLine:
    event = Event(row.event)
    news = NEWS[event]
    return NewsLine(
        id=row.id,
        kind=news.kind,
        problem=event in PROBLEMS,
        title=news.title.format(amount=cedis(row.amount)),
        text=news.body,
        path=page_of(event, row.merchant_id, row.payment_id),
        simulated=row.simulated,
        shop=row.business_name if row.shops > 1 else None,
        created_at=row.created_at,
        new=row.created_at > seen,
    )


def _events_for(role: MerchantRole) -> list[Event]:
    kinds = kinds_for(role)
    return [event for event, news in NEWS.items() if news.kind in kinds]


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
