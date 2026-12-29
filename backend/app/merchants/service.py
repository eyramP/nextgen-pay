import uuid

from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.app.merchants.models import Merchant, MerchantMember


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
