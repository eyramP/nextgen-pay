import asyncio
import uuid
from datetime import datetime, timedelta

from sqlmodel import col, delete, select
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.app.auth.models import User, utc_now
from backend.app.auth.utils import generate_otp, hash_otp, otp_matches
from backend.app.core.config import settings
from backend.app.core.emails import messages
from backend.app.core.errors import api_error
from backend.app.core.logging import get_logger
from backend.app.core.rate_limit import limit_name_checks, limit_payout_codes
from backend.app.merchants.service import get_merchant, lock_merchant, owner_emails
from backend.app.notifications.service import Event, notify, record_news
from backend.app.payouts.institutions import (
    INSTITUTIONS,
    account_name,
    account_number,
)
from backend.app.payouts.models import PayoutAccount
from backend.app.payouts.providers import ProviderUnavailable, get_provider
from backend.app.payouts.simulator import SIMULATOR

logger = get_logger()

PROVIDER_TIMEOUT_SECONDS = 10
# How long a different account waits, so a thief can't redirect money at once.
# The Payouts page and docs/testing-payments.md say it too
CHANGE_WAIT = timedelta(hours=24)


async def get_accounts(
    merchant_id: uuid.UUID, session: AsyncSession, at: datetime | None = None
) -> tuple[PayoutAccount | None, PayoutAccount | None]:
    """The one this shop is paid on at a moment, or now, and the change that waits.

    A change takes over by itself when its time comes. The old one is only marked as
    ended when the owner makes the next change.
    """
    return (await find_accounts({merchant_id}, session, at))[merchant_id]


async def find_accounts(
    merchant_ids: set[uuid.UUID], session: AsyncSession, at: datetime | None = None
) -> dict[uuid.UUID, tuple[PayoutAccount | None, PayoutAccount | None]]:
    """The same for several shops"""
    found = await _find_saved(merchant_ids, session)
    for merchant_id, (_, change) in found.items():
        if change and change.starts_at <= (at or utc_now()):
            found[merchant_id] = change, None
    return found


async def _get_saved(
    merchant_id: uuid.UUID, session: AsyncSession
) -> tuple[PayoutAccount | None, PayoutAccount | None]:
    return (await _find_saved({merchant_id}, session))[merchant_id]


async def _find_saved(
    merchant_ids: set[uuid.UUID], session: AsyncSession
) -> dict[uuid.UUID, tuple[PayoutAccount | None, PayoutAccount | None]]:
    """Without looking at the time. The database allows one of each."""
    accounts = (
        await session.exec(
            select(PayoutAccount)
            .where(
                col(PayoutAccount.merchant_id).in_(merchant_ids),
                col(PayoutAccount.confirmed_at).is_not(None),
                col(PayoutAccount.ended_at).is_(None),
            )
            .execution_options(populate_existing=True)
        )
    ).all()
    in_use = {a.merchant_id: a for a in accounts if a.starts_at is None}
    changes = {a.merchant_id: a for a in accounts if a.starts_at}
    return {id: (in_use.get(id), changes.get(id)) for id in merchant_ids}


async def _check_is_different(
    merchant_id: uuid.UUID, institution: str, number: str, session: AsyncSession
) -> None:
    in_use, change = await get_accounts(merchant_id, session)
    for account, message in (
        (in_use, "Your payouts already go to this account"),
        (change, "You are already changing to this account"),
    ):
        if account and (account.institution, account.number) == (institution, number):
            raise api_error(409, message)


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
                col(PayoutAccount.confirmed_at).is_(None),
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
    await _check_is_different(merchant_id, institution, number, session)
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
    await _check_is_different(merchant_id, institution, number, session)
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


def _holder(account: PayoutAccount) -> str:
    simulated = " (simulated name)" if account.provider == SIMULATOR else ""
    return account.holder_name + simulated


async def send_code(
    merchant_id: uuid.UUID, id: uuid.UUID, user: User, session: AsyncSession
) -> None:
    await limit_payout_codes(user.id)
    await lock_merchant(merchant_id, session)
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
        account_name(draft.institution, draft.number),
        _holder(draft),
    )


async def confirm(
    merchant_id: uuid.UUID,
    id: uuid.UUID,
    user_id: uuid.UUID,
    code: str,
    session: AsyncSession,
) -> PayoutAccount:
    """Use this account: at once if it is the first one, or else after a wait.

    Safe to repeat.
    """
    # So guesses sent at the same time are all counted, and changes don't mix
    await lock_merchant(merchant_id, session)
    in_use, change = await get_accounts(merchant_id, session)
    for account in (in_use, change):
        if account and account.id == id and account.created_by == user_id:
            return account  # the first reply was lost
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
    if change:
        change.ended_at = now
    if in_use:
        await _make_room(in_use, session)
    await session.flush()  # first, because the database allows only one of each
    draft.confirmed_at = now
    if in_use:
        draft.starts_at = now + CHANGE_WAIT
    draft.code_hash = ""
    draft.code_expires_at = None
    await session.flush()
    await _delete_drafts(merchant_id, session)
    if in_use:
        await record_news(
            Event.ACCOUNT_CHANGED,
            merchant_id,
            draft.id,
            0,
            session,
            simulated=draft.provider == SIMULATOR,
        )
    await session.commit()
    if in_use:
        logger.info(f"Merchant {merchant_id} changes its account, asked by {user_id}")
        notify(
            Event.ACCOUNT_CHANGED,
            merchant_id,
            draft.id,
            simulated=draft.provider == SIMULATOR,
        )
        await _email_about_change(in_use, draft, session)
    else:
        logger.info(f"Merchant {merchant_id} has a payout account, added by {user_id}")
    return draft


async def _make_room(in_use: PayoutAccount, session: AsyncSession) -> None:
    """If this one was a change itself, end the account it took over from"""
    if in_use.starts_at is None:
        return
    replaced, _ = await _get_saved(in_use.merchant_id, session)
    if replaced:
        replaced.ended_at = in_use.starts_at
        await session.flush()  # before this one takes its place
    in_use.starts_at = None


async def _email_about_change(
    old: PayoutAccount, new: PayoutAccount, session: AsyncSession
) -> None:
    """To every owner, also the one who asked: it may be someone using their phone.
    The change is saved already, so an email that can't be sent never raises."""
    try:
        merchant = await get_merchant(new.merchant_id, session)
        for email in await owner_emails(new.merchant_id, session):
            messages.send_payout_account_changed_email(
                email,
                business_name=merchant.business_name,
                old_account=account_name(old.institution, old.number),
                new_account=account_name(new.institution, new.number),
                holder_name=_holder(new),
                starts_at=new.starts_at,
            )
    except Exception as e:
        # Only the kind of error, because the rest can hold their email
        logger.error(
            f"No email about the changed account of merchant {new.merchant_id}: "
            f"{type(e).__name__}"
        )


async def cancel_change(
    merchant_id: uuid.UUID, id: uuid.UUID, session: AsyncSession
) -> None:
    """Keep the account in use. Safe to repeat."""
    await lock_merchant(merchant_id, session)
    account = (
        await session.exec(
            select(PayoutAccount).where(
                PayoutAccount.id == id,
                PayoutAccount.merchant_id == merchant_id,
                col(PayoutAccount.confirmed_at).is_not(None),
            )
        )
    ).first()
    if account is None:
        raise api_error(404, "We can't find this change")
    now = utc_now()
    if account.starts_at is None or (
        account.ended_at is None and account.starts_at <= now
    ):
        raise api_error(409, "This account is used already", "You can change it again")
    if account.ended_at is None:
        account.ended_at = now
        await session.commit()
        logger.info(f"Merchant {merchant_id} cancelled the change of its account")


async def use_again(
    merchant_id: uuid.UUID, id: uuid.UUID, session: AsyncSession
) -> PayoutAccount:
    """The owner says the account works again. Safe to repeat.

    No code is needed, because the money goes to the same account as before.
    """
    await lock_merchant(merchant_id, session)
    account, _ = await get_accounts(merchant_id, session)
    if account is None or account.id != id:
        raise api_error(404, "The shop no longer uses this account")
    account.stopped_at = None
    await session.commit()
    return account
