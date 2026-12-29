import asyncio
import uuid
from datetime import timedelta

from sqlmodel import col, delete, select
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.app.auth.models import User, utc_now
from backend.app.auth.utils import generate_otp, hash_otp, otp_matches
from backend.app.core.config import settings
from backend.app.core.emails import messages
from backend.app.core.errors import api_error
from backend.app.core.logging import get_logger
from backend.app.core.rate_limit import limit_name_checks, limit_payout_codes
from backend.app.merchants.service import get_merchant, lock_merchant
from backend.app.payouts.institutions import (
    INSTITUTIONS,
    account_number,
    hidden_number,
)
from backend.app.payouts.models import PayoutAccount
from backend.app.payouts.providers import ProviderUnavailable, get_provider
from backend.app.payouts.simulator import SIMULATOR

logger = get_logger()

PROVIDER_TIMEOUT_SECONDS = 10


async def get_account(
    merchant_id: uuid.UUID, session: AsyncSession
) -> PayoutAccount | None:
    """The one this shop is paid on"""
    return (
        await session.exec(
            select(PayoutAccount).where(
                PayoutAccount.merchant_id == merchant_id,
                col(PayoutAccount.confirmed_at).is_not(None),
            )
        )
    ).first()


async def _check_has_none(merchant_id: uuid.UUID, session: AsyncSession) -> None:
    if await get_account(merchant_id, session):
        raise api_error(409, "This shop already has a payout account")


async def _get_draft(
    merchant_id: uuid.UUID, id: uuid.UUID, user_id: uuid.UUID, session: AsyncSession
) -> PayoutAccount:
    """Only for the person who started it, because the code goes to their email"""
    draft = (
        await session.exec(
            select(PayoutAccount)
            .where(
                PayoutAccount.id == id,
                PayoutAccount.merchant_id == merchant_id,
                PayoutAccount.created_by == user_id,
            )
            .execution_options(populate_existing=True)
        )
    ).first()
    if draft is None:
        raise api_error(404, "We no longer have these details", "Please start again")
    return draft


async def look_up(
    merchant_id: uuid.UUID,
    user_id: uuid.UUID,
    institution: str,
    typed: str,
    session: AsyncSession,
) -> PayoutAccount:
    """Find whose account this is, and keep it as a draft"""
    if settings.ENVIRONMENT == "production":
        # Only the simulator exists, and it must never look like the real thing
        raise api_error(503, "Payouts are not switched on yet")
    if institution not in INSTITUTIONS:
        raise api_error(422, "Choose a mobile money network or a bank")
    try:
        number = account_number(institution, typed)
    except ValueError as e:
        raise api_error(422, str(e))
    await _check_has_none(merchant_id, session)
    await limit_name_checks(user_id)

    await session.commit()  # frees the connection while we wait for the provider
    try:
        async with asyncio.timeout(PROVIDER_TIMEOUT_SECONDS):
            name = await get_provider(SIMULATOR).holder(institution, number)
    except (ProviderUnavailable, TimeoutError):
        logger.warning("No answer when looking up an account holder")
        raise api_error(
            503, "We can't check this account right now", "Please try again shortly"
        )
    if name is None:
        raise api_error(
            422,
            f"{INSTITUTIONS[institution]} can't find this account",
            "Check the number",
        )

    await lock_merchant(merchant_id, session)
    await _check_has_none(merchant_id, session)
    await _delete_drafts(merchant_id, session, user_id)
    draft = PayoutAccount(
        merchant_id=merchant_id,
        created_by=user_id,
        institution=institution,
        number=number,
        holder_name=name,
        provider=SIMULATOR,
    )
    session.add(draft)
    await session.commit()
    return draft


async def _delete_drafts(
    merchant_id: uuid.UUID, session: AsyncSession, user_id: uuid.UUID | None = None
) -> None:
    """No number is kept that nobody confirmed. With a user, only theirs."""
    query = delete(PayoutAccount).where(
        col(PayoutAccount.merchant_id) == merchant_id,
        col(PayoutAccount.confirmed_at).is_(None),
    )
    if user_id:
        query = query.where(col(PayoutAccount.created_by) == user_id)
    await session.exec(query)


def _purpose(draft: PayoutAccount) -> str:
    """Part of the code's hash, so it approves this account and nothing else"""
    return f"payout-account:{draft.id}"


async def send_code(
    merchant_id: uuid.UUID, id: uuid.UUID, user: User, session: AsyncSession
) -> None:
    await limit_payout_codes(user.id)
    await lock_merchant(merchant_id, session)
    await _check_has_none(merchant_id, session)
    draft = await _get_draft(merchant_id, id, user.id, session)
    code = generate_otp()
    draft.code_hash = hash_otp(code, user.id, _purpose(draft))
    draft.code_attempts = 0
    draft.code_expires_at = utc_now() + timedelta(
        minutes=settings.OTP_EXPIRATION_MINUTES
    )
    merchant = await get_merchant(merchant_id, session)
    await session.commit()
    messages.send_payout_account_code_email(
        user.email,
        code,
        merchant.business_name,
        f"{INSTITUTIONS[draft.institution]} "
        f"{hidden_number(draft.institution, draft.number)}",
        draft.holder_name
        + (" (simulated name)" if draft.provider == SIMULATOR else ""),
    )


async def confirm(
    merchant_id: uuid.UUID,
    id: uuid.UUID,
    user_id: uuid.UUID,
    code: str,
    session: AsyncSession,
) -> PayoutAccount:
    """Start paying the shop on this account. Safe to repeat."""
    # So guesses sent at the same time are all counted, and only one account wins
    await lock_merchant(merchant_id, session)
    in_use = await get_account(merchant_id, session)
    if in_use and in_use.id == id and in_use.created_by == user_id:
        return in_use  # the first reply was lost
    if in_use:
        raise api_error(409, "This shop already has a payout account")
    draft = await _get_draft(merchant_id, id, user_id, session)

    now = utc_now()
    correct = (
        draft.code_expires_at is not None
        and draft.code_expires_at > now
        and draft.code_attempts < settings.LOGIN_ATTEMPTS
        and otp_matches(code, draft.code_hash, user_id, _purpose(draft))
    )
    if not correct:
        draft.code_attempts += 1
        await session.commit()
        # Not 401, which would sign them out
        raise api_error(
            400, "Invalid or expired code", "Check the code or ask for a new one"
        )
    draft.confirmed_at = now
    draft.code_hash = ""
    draft.code_expires_at = None
    await session.flush()
    await _delete_drafts(merchant_id, session)
    await session.commit()
    logger.info(f"Merchant {merchant_id} has a payout account, added by {user_id}")
    return draft


async def use_again(
    merchant_id: uuid.UUID, id: uuid.UUID, session: AsyncSession
) -> PayoutAccount:
    """The owner says the account works again. Safe to repeat.

    No code is needed, because the money goes to the same account as before.
    """
    await lock_merchant(merchant_id, session)
    account = await get_account(merchant_id, session)
    if account is None or account.id != id:
        raise api_error(404, "The shop no longer uses this account")
    account.stopped_at = None
    await session.commit()
    return account
