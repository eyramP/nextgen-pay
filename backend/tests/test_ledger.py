import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

from backend.app.core.db import async_session
from backend.app.core.money import cedis, percentage_fee
from backend.app.ledger import service as ledger
from backend.app.ledger.models import AccountKind
from backend.app.merchants.service import new_merchant
from backend.app.scripts.show_ledger import show_ledger

SIM = ledger.provider_account("simulator")


@pytest.fixture
async def shop(db):
    merchant = new_merchant("Ama's Shop")
    db.add(merchant)
    await db.commit()
    return merchant


def sale(shop, amount=100_00, fee=1_95):
    return {
        SIM: amount,
        ledger.merchant_account(shop.id): fee - amount,
        ledger.FEES: -fee,
    }


@pytest.mark.parametrize(
    "amount,fee", [(740_00, 14_43), (1_00, 2), (1_000_00, 19_50), (1_28, 2), (1_29, 3)]
)
def test_fees_round_to_the_nearest_pesewa(amount, fee):
    assert percentage_fee(amount, 195) == fee


def test_amounts_read_as_cedis():
    assert cedis(123_456_07) == "GHS 123,456.07"
    assert cedis(-5) == "-GHS 0.05"


async def test_a_sale_is_split_between_the_merchant_and_our_fee(db, shop, capsys):
    await ledger.record("sale:1", sale(shop), db)
    await db.commit()
    assert await ledger.merchant_balance(shop.id, db) == 98_05
    assert await ledger.totals(db) == {
        AccountKind.PROVIDER: 100_00,
        AccountKind.MERCHANT: -98_05,
        AccountKind.FEES: -1_95,
    }
    # The simulator knows nothing about this made-up sale
    assert not await show_ledger()
    out = capsys.readouterr().out
    assert "GHS 98.05" in out and "The ledger balances" in out


async def test_an_unknown_merchant_has_nothing(db):
    assert await ledger.merchant_balance(uuid.uuid4(), db) == 0


async def test_the_same_event_cannot_be_recorded_twice(db, shop):
    shop_id = shop.id
    await ledger.record("sale:1", sale(shop), db)
    await db.commit()
    with pytest.raises(IntegrityError):
        await ledger.record("sale:1", sale(shop), db)
    await db.rollback()
    assert await ledger.merchant_balance(shop_id, db) == 98_05


@pytest.mark.parametrize("amounts", [{SIM: 100}, {SIM: 100, ledger.FEES: -99}, {}])
async def test_the_code_refuses_entries_that_do_not_balance(db, amounts):
    with pytest.raises(ValueError):
        await ledger.record("bad", amounts, db)


async def _sql(*statements: str) -> None:
    async with async_session() as session:
        for statement in statements:
            await session.exec(text(statement))
        await session.commit()


@pytest.mark.parametrize(
    "statements",
    [
        # More money added to an old transaction
        ["insert into ledgerentry (transaction_id, account_id, amount) "
         "select transaction_id, account_id, 5 from ledgerentry limit 1"],
        # The same, but balanced
        ["insert into ledgerentry (transaction_id, account_id, amount) "
         "select transaction_id, account_id, x from ledgerentry, "
         "(values (5), (-5)) as v(x) where amount > 0"],
        # A transaction with nothing in it
        ["insert into ledgertransaction (key, created_at) values ('empty', now())"],
        ["update ledgerentry set amount = amount * 2"],
        ["update ledgertransaction set key = 'x'"],
        ["update ledgeraccount set merchant_id = null"],
        ["delete from ledgerentry"],
        ["truncate ledgerentry"],
        ["delete from payment", "delete from merchant"],
    ],
)
async def test_the_database_itself_protects_the_ledger(db, shop, statements):
    await ledger.record("sale:1", sale(shop), db)
    await db.commit()
    with pytest.raises(DBAPIError):
        await _sql(*statements)
    assert await ledger.merchant_balance(shop.id, db) == 98_05
