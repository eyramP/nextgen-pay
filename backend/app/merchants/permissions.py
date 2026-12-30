from enum import Enum

from backend.app.merchants.models import MerchantRole


class Permission(str, Enum):
    VIEW_PAYMENTS = "view_payments"
    VIEW_BALANCE = "view_balance"
    REQUEST_PAYMENT = "request_payment"
    REFUND = "refund"
    MANAGE_PAYOUTS = "manage_payouts"
    MANAGE_API_KEYS = "manage_api_keys"
    MANAGE_TEAM = "manage_team"


ROLE_PERMISSIONS: dict[MerchantRole, frozenset[Permission]] = {
    MerchantRole.OWNER: frozenset(Permission),
    # Everything except where the money goes
    MerchantRole.ADMIN: frozenset(Permission) - {Permission.MANAGE_PAYOUTS},
    MerchantRole.DEVELOPER: frozenset(
        {Permission.VIEW_PAYMENTS, Permission.MANAGE_API_KEYS}
    ),
    # Takes payments, but cannot send money out
    MerchantRole.CASHIER: frozenset(
        {Permission.VIEW_PAYMENTS, Permission.REQUEST_PAYMENT}
    ),
}
