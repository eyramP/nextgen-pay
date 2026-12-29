import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import ScalarSelect, func
from sqlalchemy.dialects.postgresql import insert
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.app.ledger.models import (
    AccountKind,
    LedgerAccount,
    LedgerEntry,
    LedgerTransaction,
)


@dataclass(frozen=True)
class Account:
    code: str
    kind: AccountKind
    merchant_id: uuid.UUID | None = None


FEES = Account("fees", AccountKind.FEES)
IN_TRANSIT = Account("in_transit", AccountKind.IN_TRANSIT)


def provider_account(provider: str) -> Account:
    return Account(f"provider:{provider}", AccountKind.PROVIDER)


def merchant_account(merchant_id: uuid.UUID) -> Account:
    return Account(f"merchant:{merchant_id}", AccountKind.MERCHANT, merchant_id)


async def _account_ids(
    accounts: list[Account], session: AsyncSession
) -> dict[str, int]:
    """Finds the accounts, opening any that are new"""

    async def find() -> dict[str, int]:
        rows = await session.exec(
            select(LedgerAccount.code, LedgerAccount.id).where(
                col(LedgerAccount.code).in_([a.code for a in accounts])
            )
        )
        return dict(rows.all())

    found = await find()
    # Always in the same order, so two payments never wait for each other
    missing = sorted(
        (a for a in accounts if a.code not in found), key=lambda a: a.code
    )
    for account in missing:
        await session.exec(
            insert(LedgerAccount)
            .values(
                code=account.code, kind=account.kind, merchant_id=account.merchant_id
            )
            .on_conflict_do_nothing(index_elements=["code"])
        )
    return await find() if missing else found


async def record(key: str, amounts: dict[Account, int], session: AsyncSession) -> None:
    """Record one movement of money. The caller commits it with its own change.

    Fails if the amounts do not add up to zero or the key was used before.
    """
    amounts = {account: amount for account, amount in amounts.items() if amount}
    if sum(amounts.values()) != 0 or not amounts:
        raise ValueError(f"Ledger entries for {key} do not balance")
    ids = await _account_ids(list(amounts), session)
    transaction = LedgerTransaction(key=key)
    session.add(transaction)
    await session.flush()
    session.add_all(
        LedgerEntry(
            transaction_id=transaction.id, account_id=ids[account.code], amount=amount
        )
        for account, amount in amounts.items()
    )
    await session.flush()


def balance_of(merchant_id: uuid.UUID) -> ScalarSelect[int]:
    """What we owe this merchant, in pesewas, to use inside another query"""
    return (
        select(-func.coalesce(func.sum(LedgerEntry.amount), 0))
        .join(LedgerAccount, col(LedgerAccount.id) == col(LedgerEntry.account_id))
        .where(LedgerAccount.code == merchant_account(merchant_id).code)
        .scalar_subquery()
    )


async def merchant_balance(merchant_id: uuid.UUID, session: AsyncSession) -> int:
    return int((await session.exec(select(balance_of(merchant_id)))).one())


async def totals(session: AsyncSession) -> dict[AccountKind, int]:
    """The sum of each kind of account. Together they are always zero."""
    rows = await session.exec(
        select(LedgerAccount.kind, func.sum(LedgerEntry.amount))
        .join(LedgerEntry, col(LedgerEntry.account_id) == col(LedgerAccount.id))
        .group_by(LedgerAccount.kind)
    )
    return {kind: int(total) for kind, total in rows}


async def providers(session: AsyncSession) -> list[str]:
    """Those that ever held money for us"""
    codes = await session.exec(
        select(LedgerAccount.code).where(LedgerAccount.kind == AccountKind.PROVIDER)
    )
    return [code.removeprefix("provider:") for code in codes]


async def held_by(
    provider: str, until: datetime, session: AsyncSession
) -> tuple[int, set[uuid.UUID]]:
    """What a provider should hold, from what we had recorded at a moment.

    Also the payments, refunds and payouts that we recorded since then.
    """
    earlier = LedgerTransaction.created_at < until
    held, later = (
        await session.exec(
            select(
                func.coalesce(func.sum(LedgerEntry.amount).filter(earlier), 0),
                func.array_agg(LedgerTransaction.key).filter(~earlier),
            )
            .select_from(LedgerEntry)
            .join(LedgerAccount, col(LedgerAccount.id) == col(LedgerEntry.account_id))
            .join(
                LedgerTransaction,
                col(LedgerTransaction.id) == col(LedgerEntry.transaction_id),
            )
            .where(LedgerAccount.code == provider_account(provider).code)
        )
    ).one()
    # Their keys are like refund:{id}:refunded
    return int(held), {uuid.UUID(key.split(":")[1]) for key in later or []}
