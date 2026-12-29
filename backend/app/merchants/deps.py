import uuid

from backend.app.auth.deps import CurrentUser, DbSession
from backend.app.core.errors import api_error
from backend.app.merchants.models import MerchantMember
from backend.app.merchants.permissions import ROLE_PERMISSIONS, Permission
from backend.app.merchants.service import get_membership


def allows(member: MerchantMember, permission: Permission) -> bool:
    return permission in ROLE_PERMISSIONS[member.role]


def require_permission(permission: Permission):
    """For routes under /merchants/{merchant_id}. Every one of them must use this."""

    async def check(
        merchant_id: uuid.UUID, user: CurrentUser, session: DbSession
    ) -> MerchantMember:
        member = await get_membership(user.id, merchant_id, session)
        if member is None:
            # The same as for a merchant that does not exist
            raise api_error(404, "Merchant not found")
        if not allows(member, permission):
            raise api_error(
                403, "Your role does not allow this", "Ask the owner of the business"
            )
        return member

    return check
