import secrets
import uuid
from collections.abc import Sequence
from enum import Enum

from sqlalchemy import Row, Select, tuple_
from sqlmodel import col, or_, select
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.app.auth.models import User
from backend.app.core.errors import api_error
from backend.app.merchants.models import (
    Merchant,
    MerchantKind,
    MerchantMember,
    MerchantRole,
    Papers,
    PapersStatus,
    Paused,
)

# Placeholders until the business agrees its real terms. Amounts are pesewas.
# The business limits are only for a business that our staff have checked
FEE_BPS = 195
LIMITS = {
    MerchantKind.INDIVIDUAL: {"payment_limit": 1_000_00, "daily_limit": 5_000_00},
    MerchantKind.BUSINESS: {"payment_limit": 10_000_00, "daily_limit": 100_000_00},
}


# Without 0, 1, i, l and o, which are easy to mix up when read from a poster
CODE_LETTERS = "23456789abcdefghjkmnpqrstuvwxyz"
CODE_LENGTH = 8


def random_code(length: int) -> str:
    return "".join(secrets.choice(CODE_LETTERS) for _ in range(length))


def new_merchant(
    business_name: str, kind: MerchantKind = MerchantKind.INDIVIDUAL
) -> Merchant:
    """Whatever kind they say they are, everyone starts with the lower limits"""
    return Merchant(
        code=random_code(CODE_LENGTH),
        business_name=business_name,
        kind=kind,
        fee_bps=FEE_BPS,
        **LIMITS[MerchantKind.INDIVIDUAL],
    )


async def get_by_code(code: str, session: AsyncSession) -> Merchant | None:
    return (await session.exec(select(Merchant).where(Merchant.code == code))).first()


async def get_merchant(merchant_id: uuid.UUID, session: AsyncSession) -> Merchant:
    return (
        await session.exec(select(Merchant).where(Merchant.id == merchant_id))
    ).one()


async def find_merchant(
    merchant_id: uuid.UUID, session: AsyncSession
) -> Merchant | None:
    return await session.get(Merchant, merchant_id)


async def find_merchants(
    merchant_ids: set[uuid.UUID], session: AsyncSession
) -> Sequence[Merchant]:
    found = await session.exec(
        select(Merchant).where(col(Merchant.id).in_(merchant_ids))
    )
    return found.all()


async def search(
    text: str,
    also: Select | None,
    after: uuid.UUID | None,
    limit: int,
    session: AsyncSession,
) -> tuple[Sequence[Merchant], uuid.UUID | None]:
    """By name or code, or by the owner's email once it has an @. "also" selects the ids
    of others to include. Returns where the next page starts too, if there is one."""
    ways = [
        col(Merchant.business_name).icontains(text, autoescape=True),
        col(Merchant.code).startswith(text.lower(), autoescape=True),
    ]
    if "@" in text:
        ways.append(
            col(Merchant.id).in_(
                select(MerchantMember.merchant_id)
                .join(User, col(User.id) == col(MerchantMember.user_id))
                .where(
                    MerchantMember.role == MerchantRole.OWNER,
                    col(User.email).startswith(text.lower(), autoescape=True),
                )
            )
        )
    if also is not None:
        ways.append(col(Merchant.id).in_(also))
    order = tuple_(col(Merchant.business_name), col(Merchant.id))
    query = select(Merchant).where(or_(*ways))
    if after:
        last = await find_merchant(after, session)
        if last:
            query = query.where(order > tuple_(last.business_name, last.id))
    query = query.order_by(col(Merchant.business_name), col(Merchant.id))
    found = (await session.exec(query.limit(limit + 1))).all()
    page = found[:limit]
    return page, page[-1].id if len(found) > limit else None


class Show(str, Enum):
    """Which shops to list"""

    ALL = "all"
    PAUSED = "paused"  # also only its payouts
    PAPERS = "papers"  # that wait for a check


async def list_shops(
    show: Show, before: uuid.UUID | None, limit: int, session: AsyncSession
) -> tuple[Sequence[Row[tuple[Merchant, bool]]], uuid.UUID | None]:
    """Newest first, and whether their papers wait. Also returns where the next page
    starts, if there is one."""
    papers_wait = (
        select(Papers.id)
        .where(Papers.merchant_id == Merchant.id, Papers.status == PapersStatus.WAITING)
        .exists()
    )
    newest_first = tuple_(col(Merchant.created_at), col(Merchant.id))
    query = select(Merchant, papers_wait)
    if show == Show.PAUSED:
        query = query.where(Merchant.paused != Paused.NOTHING)
    elif show == Show.PAPERS:
        query = query.where(papers_wait)
    if before:
        last = await find_merchant(before, session)
        if last is None:
            raise api_error(404, "Shop not found")
        query = query.where(newest_first < tuple_(last.created_at, last.id))
    query = query.order_by(col(Merchant.created_at).desc(), col(Merchant.id).desc())
    found = (await session.exec(query.limit(limit + 1))).all()
    page = found[:limit]
    return page, page[-1][0].id if len(found) > limit else None


async def list_team(
    merchant_ids: Sequence[uuid.UUID],
    session: AsyncSession,
    role: MerchantRole | None = None,
) -> Sequence[Row[tuple[MerchantMember, User]]]:
    """In the order they joined. With a role, only those"""
    query = (
        select(MerchantMember, User)
        .join(User, col(User.id) == col(MerchantMember.user_id))
        .where(col(MerchantMember.merchant_id).in_(merchant_ids))
    )
    if role:
        query = query.where(MerchantMember.role == role)
    query = query.order_by(col(MerchantMember.created_at), col(MerchantMember.id))
    return (await session.exec(query)).all()


async def lock_merchant(merchant_id: uuid.UUID, session: AsyncSession) -> Merchant:
    """Makes others wait for this merchant until the next commit"""
    result = await session.exec(
        select(Merchant)
        .where(Merchant.id == merchant_id)
        .with_for_update(key_share=True)
        .execution_options(populate_existing=True)
    )
    return result.one()


async def is_checked_business(merchant_id: uuid.UUID, session: AsyncSession) -> bool:
    """Whether we approved its papers. A shop's kind can also be only what it told us"""
    found = await session.exec(
        select(Papers.id).where(
            Papers.merchant_id == merchant_id, Papers.status == PapersStatus.APPROVED
        )
    )
    return found.first() is not None


async def list_memberships(user_id: uuid.UUID, session: AsyncSession) -> list[dict]:
    rows = await session.exec(
        select(Merchant.id, Merchant.code, Merchant.business_name, MerchantMember.role)
        .join(MerchantMember, col(MerchantMember.merchant_id) == col(Merchant.id))
        .where(MerchantMember.user_id == user_id)
        .order_by(col(Merchant.business_name))
    )
    return [
        {"merchant_id": id, "code": code, "business_name": name, "role": role}
        for id, code, name, role in rows
    ]


async def get_membership(
    user_id: uuid.UUID, merchant_id: uuid.UUID, session: AsyncSession
) -> MerchantMember | None:
    return (
        await session.exec(
            select(MerchantMember).where(
                MerchantMember.user_id == user_id,
                MerchantMember.merchant_id == merchant_id,
            )
        )
    ).first()


async def owner_emails(merchant_id: uuid.UUID, session: AsyncSession) -> list[str]:
    owners = await session.exec(
        select(User.email)
        .join(MerchantMember, col(MerchantMember.user_id) == col(User.id))
        .where(
            MerchantMember.merchant_id == merchant_id,
            MerchantMember.role == MerchantRole.OWNER,
        )
    )
    return list(owners.all())
