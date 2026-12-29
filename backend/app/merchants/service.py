import secrets
import uuid

from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.app.auth.models import User
from backend.app.merchants.models import (
    Merchant,
    MerchantKind,
    MerchantMember,
    MerchantRole,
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
    return (await session.exec(select(Merchant).where(Merchant.id == merchant_id))).one()


async def lock_merchant(merchant_id: uuid.UUID, session: AsyncSession) -> Merchant:
    """Makes others wait for this merchant until the next commit"""
    result = await session.exec(
        select(Merchant)
        .where(Merchant.id == merchant_id)
        .with_for_update(key_share=True)
        .execution_options(populate_existing=True)
    )
    return result.one()


async def list_memberships(user_id: uuid.UUID, session: AsyncSession) -> list[dict]:
    rows = await session.exec(
        select(
            Merchant.id, Merchant.code, Merchant.business_name, MerchantMember.role
        )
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
