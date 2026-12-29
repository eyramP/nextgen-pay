import uuid

from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.app.merchants.models import Merchant, MerchantKind, MerchantMember

# Placeholders until the business agrees its real terms. Amounts are pesewas
FEE_BPS = 195
LIMITS = {
    MerchantKind.INDIVIDUAL: {"payment_limit": 1_000_00, "daily_limit": 5_000_00},
    MerchantKind.BUSINESS: {"payment_limit": 10_000_00, "daily_limit": 100_000_00},
}


def new_merchant(
    business_name: str, kind: MerchantKind = MerchantKind.INDIVIDUAL
) -> Merchant:
    """Everyone starts with the lower limits until their business is checked"""
    return Merchant(
        business_name=business_name, kind=kind, fee_bps=FEE_BPS, **LIMITS[kind]
    )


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
        select(Merchant.id, Merchant.business_name, MerchantMember.role)
        .join(MerchantMember, col(MerchantMember.merchant_id) == col(Merchant.id))
        .where(MerchantMember.user_id == user_id)
        .order_by(col(Merchant.business_name))
    )
    return [
        {"merchant_id": id, "business_name": name, "role": role}
        for id, name, role in rows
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
