"""Telling owners what happened to their payouts"""

import uuid

from backend.app.core.config import settings
from backend.app.core.db import async_session
from backend.app.core.emails import messages
from backend.app.core.logging import get_logger
from backend.app.core.money import cedis
from backend.app.merchants.models import Paused
from backend.app.merchants.service import get_merchant, owner_emails
from backend.app.payouts.institutions import account_name
from backend.app.payouts.models import (
    Payout,
    PayoutAccount,
    PayoutFailure,
    PayoutStatus,
)
from backend.app.payouts.simulator import SIMULATOR

logger = get_logger()

NEXT_WORKING_DAY = (
    "The money is back in your balance. We try again on the next working day."
)

# Why, and what happens next
FAILED = {
    PayoutFailure.ACCOUNT: (
        "The account couldn't receive the money.",
        "The money is back in your balance, and payouts have stopped. Ask your bank or "
        "mobile money network what is wrong. When it is solved, open Payouts and choose "
        "to use it again. You can also change the account there.",
    ),
    PayoutFailure.PROVIDER: (
        "Something went wrong at the company that sends the money.",
        NEXT_WORKING_DAY,
    ),
    PayoutFailure.NOT_SENT: (
        "It didn't reach the company that sends the money.",
        NEXT_WORKING_DAY,
    ),
    PayoutFailure.REFUSED: (
        "We checked this payout and didn't send it.",
        "The money is back in your balance, and your payouts are paused. Do you have a "
        f"question, or do you disagree? Write to {settings.SUPPORT_EMAIL}.",
    ),
}
WAITING = (
    "We check large payouts before we send them.",
    "You don't have to do anything. The money is set aside for you.",
)


async def email_owner(
    payout_id: uuid.UUID,
    next_account: PayoutAccount | None = None,
    why: str | None = None,
) -> None:
    """After a payout failed or has to wait. The money is already saved, so an email
    that can't be sent never raises. With a different account for the next payout,
    nothing has stopped. Why is what our staff wrote."""
    try:
        async with async_session() as session:
            payout = await session.get_one(Payout, payout_id)
            account = await session.get_one(PayoutAccount, payout.account_id)
            merchant = await get_merchant(payout.merchant_id, session)
            owners = await owner_emails(payout.merchant_id, session)
        failed = payout.status == PayoutStatus.FAILED
        reason, what_next = (
            FAILED[payout.failure_reason or PayoutFailure.PROVIDER]
            if failed
            else WAITING
        )
        # The owner still has to solve that, also while it is paused
        stopped = payout.failure_reason == PayoutFailure.ACCOUNT and not next_account
        refused = payout.failure_reason == PayoutFailure.REFUSED
        if refused:
            reason += f" Why: {why}" if why else ""
        elif failed and not stopped and merchant.paused != Paused.NOTHING:
            what_next = (
                "The money is back in your balance. It stays there while your payouts "
                "are paused."
            )
        elif next_account:
            name = account_name(next_account.institution, next_account.number)
            what_next = (
                f"The money is back in your balance. The next payout goes to {name}."
            )
        for email in owners:
            messages.send_payout_problem_email(
                email,
                failed=failed,
                business_name=merchant.business_name,
                amount=cedis(payout.amount),
                account=account_name(account.institution, account.number),
                reason=reason,
                what_next=what_next,
                simulated=payout.provider == SIMULATOR,
            )
    except Exception as e:
        # Only the kind of error, because the rest can hold their email
        logger.error(f"No email about payout {payout_id}: {type(e).__name__}")
