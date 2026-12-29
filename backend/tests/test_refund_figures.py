"""Sales stay as they were. Refunds have their own line, on Home and in payouts"""

import asyncio
import uuid
from datetime import timedelta
from unittest.mock import patch

import pytest
from sqlalchemy.exc import IntegrityError
from sqlmodel import col, select, update

from backend.app.auth.models import utc_now
from backend.app.merchants.models import MerchantRole
from backend.app.payments import refunds
from backend.app.payments.models import Payment, Refund, RefundFailure
from backend.app.payments.providers import RefundResult, RefundState
from backend.app.payouts import payday
from backend.app.payouts.models import Payout
from backend.tests.test_home import home
from backend.tests.test_payments import balance
from backend.tests.test_payout_account import add, set_role
from backend.tests.test_payout_problems import use_again
from backend.tests.test_payouts import (
    MONDAY,
    SEVEN,
    arrive,
    at,
    next_payout,
    pay_if_due,
    payouts,
    sell,
    share,
)
from backend.tests.test_refunds import hold, refund, sell_held, settle

__all__ = ["hold"]  # a fixture

DAY = timedelta(days=1)
FAILED = RefundResult(RefundState.FAILED, reason=RefundFailure.ACCOUNT)


async def refund_at(when, who, shop, payment, amount) -> uuid.UUID:
    with patch.object(refunds, "utc_now", lambda: when):
        r = await refund(who, shop, payment, amount)
    assert r.status_code == 201, r.text
    return uuid.UUID(r.json()["id"])


def parts(payout: dict) -> dict:
    """Only those that are not zero, and they must add up"""
    names = ("sales", "fees", "refunds", "held_back", "released", "left_over")
    found = {name: payout[name] for name in names}
    signs = (1, -1, -1, -1, 1, 1)
    assert payout["amount"] == sum(
        s * v for s, v in zip(signs, found.values(), strict=False)
    )
    assert all(value >= 0 for value in found.values())
    return {name: value for name, value in found.items() if value}


@pytest.fixture
async def paid_shop(ama, shop, outbox) -> str:
    await add(ama, shop, outbox)
    return shop


FEE = 100_00 - share(100_00)


# Home


async def test_refunds_on_home(ama, shop, db):
    first = await sell(ama, shop, db, when=utc_now() - 2 * DAY)
    second = await sell(ama, shop, db, when=utc_now())
    before = await home(ama, shop)
    assert (before["refunded"], before["refund_count"]) == (0, 0)

    # Counted on the day it was made, not the day of the payment
    await refund(ama, shop, first, 30_00)
    await refund(ama, shop, second, 20_00)
    body = await home(ama, shop)
    assert (body["refunded"], body["refund_count"]) == (50_00, 2)
    for same in ("total", "count", "days"):
        assert body[same] == before[same]
    then = str((utc_now() - 2 * DAY).date())
    assert (await home(ama, shop, day=then))["refunded"] == 0

    await db.exec(update(Refund).values(created_at=Refund.created_at - 2 * DAY))
    await db.commit()
    assert (await home(ama, shop))["refunded"] == 0
    assert (await home(ama, shop, day=then))["refunded"] == 50_00
    assert (await home(ama, shop, "last_7_days"))["refunded"] == 50_00


async def test_a_failed_refund_does_not_count(ama, shop, db):
    id = await sell(ama, shop, db, when=utc_now())
    await refund(ama, shop, id, 30_91)
    await refund(ama, shop, id, 10_00)
    assert (await home(ama, shop))["refunded"] == 40_91
    await settle(db)
    body = await home(ama, shop)
    assert (body["refunded"], body["refund_count"]) == (10_00, 1)


async def test_home_tells_why_a_refund_failed(ama, shop, db):
    id = await sell(ama, shop, db, when=utc_now())
    assert (await home(ama, shop))["failed_refunds"] == []
    await refund(ama, shop, id, 30_91)
    assert (await home(ama, shop))["failed_refunds"] == []
    await settle(db)
    [failed] = (await home(ama, shop))["failed_refunds"]
    assert (failed["payment_id"], failed["amount"]) == (id, 30_91)
    assert failed["payment_amount"] == 100_00
    assert failed["failure_reason"] == "account"
    assert failed["customer_phone"] == "024 ••• 0000"
    # Whatever period is on screen
    assert (await home(ama, shop, "last_12_months"))["failed_refunds"] == [failed]

    # Until it was tried again
    await refund(ama, shop, id, 30_00)
    assert (await home(ama, shop))["failed_refunds"] == []


async def test_a_refund_that_fails_after_a_newer_one(ama, shop, db):
    """The newer one was not a second try, so the shop still has to hear about it"""
    id = await sell(ama, shop, db, when=utc_now())
    slow = (await refund(ama, shop, id, 30_00)).json()["id"]
    await refund(ama, shop, id, 10_00)
    await refunds.apply_result(uuid.UUID(slow), FAILED)
    [failed] = (await home(ama, shop))["failed_refunds"]
    assert failed["id"] == slow


async def test_only_the_last_failure_of_a_payment(ama, shop, db):
    ids = [await sell(ama, shop, db, when=utc_now()) for _ in range(2)]
    for id, amount in ((ids[0], 10_91), (ids[1], 11_92), (ids[0], 12_92)):
        await refund(ama, shop, id, amount)
        await settle(db)
    found = (await home(ama, shop))["failed_refunds"]
    assert [f["amount"] for f in found] == [12_92, 11_92]


async def test_an_old_failure_goes_away(ama, shop, db):
    id = await sell(ama, shop, db, when=utc_now())
    await refund(ama, shop, id, 30_91)
    await settle(db)
    await db.exec(update(Refund).values(completed_at=utc_now() - 7 * DAY))
    await db.commit()
    assert (await home(ama, shop))["failed_refunds"] == []


@pytest.mark.parametrize("role,told", [("admin", 1), ("developer", 0), ("cashier", 0)])
async def test_who_is_told(ama, shop, db, role, told):
    id = await sell(ama, shop, db, when=utc_now())
    await refund(ama, shop, id, 30_91)
    await refund(ama, shop, id, 10_00)
    await settle(db)
    await db.exec(
        update(Refund).where(Refund.amount == 10_00).values(created_at=utc_now() - DAY)
    )
    await db.commit()
    await set_role(db, MerchantRole(role))
    body = await home(ama, shop)
    assert len(body["failed_refunds"]) == told
    # Everyone who sees payments sees the figures
    assert (await home(ama, shop, "last_7_days"))["refunded"] == 10_00


async def test_the_list_shows_which_were_refunded(ama, shop, db):
    ids = [await sell(ama, shop, db, when=utc_now()) for _ in range(3)]
    await refund(ama, shop, ids[0], 100_00)
    await refund(ama, shop, ids[1], 40_00)
    page = (await ama.get(f"{shop}/payments")).json()["payments"]
    assert {p["id"]: p["refunded"] for p in page} == dict(
        zip(ids, (100_00, 40_00, 0), strict=False)
    )


# Payouts


async def test_a_payout_with_refunds(ama, paid_shop, db):
    shop = paid_shop
    id = await sell(ama, shop, db)
    await sell(ama, shop, db)
    await refund_at(at(MONDAY, 1), ama, shop, id, 30_00)
    await refund_at(at(MONDAY, 2), ama, shop, id, 5_00)
    await pay_if_due(SEVEN)
    [payout] = await payouts(ama, shop)
    assert parts(payout) == {"sales": 200_00, "fees": 2 * FEE, "refunds": 35_00}
    assert payout["amount"] == 2 * share(100_00) - 35_00


async def test_each_refund_is_in_one_payout(ama, paid_shop, db):
    shop = paid_shop
    id = await sell(ama, shop, db)
    await refund_at(at(MONDAY, 1), ama, shop, id, 30_00)
    await pay_if_due(SEVEN)
    await sell(ama, shop, db, when=SEVEN + timedelta(hours=1))
    await refund_at(SEVEN + timedelta(hours=2), ama, shop, id, 20_00)
    await pay_if_due(SEVEN + DAY)
    newest, _ = await payouts(ama, shop)
    assert parts(newest) == {"sales": 100_00, "fees": FEE, "refunds": 20_00}
    await sell(ama, shop, db, when=SEVEN + DAY)
    await pay_if_due(SEVEN + 2 * DAY)
    assert "refunds" not in parts((await payouts(ama, shop))[0])


async def test_a_refund_of_todays_sale_waits_with_it(ama, paid_shop, db):
    shop = paid_shop
    await sell(ama, shop, db)
    today = await sell(ama, shop, db, when=at(MONDAY, 5))
    await refund_at(at(MONDAY, 6), ama, shop, today, 60_00)
    await pay_if_due(SEVEN)
    [payout] = await payouts(ama, shop)
    assert parts(payout) == {"sales": 100_00, "fees": FEE}
    await pay_if_due(SEVEN + DAY)
    newest = (await payouts(ama, shop))[0]
    assert parts(newest) == {"sales": 100_00, "fees": FEE, "refunds": 60_00}


async def test_todays_sale_refunded_in_full(ama, paid_shop, db):
    """Our fee has to come from this payout, so the sale and its refund are in it"""
    shop = paid_shop
    await sell(ama, shop, db)
    today = await sell(ama, shop, db, when=at(MONDAY, 5))
    await sell(ama, shop, db, when=at(MONDAY, 5))
    await refund_at(at(MONDAY, 6), ama, shop, today, 100_00)
    await pay_if_due(SEVEN)
    [payout] = await payouts(ama, shop)
    assert parts(payout) == {"sales": 200_00, "fees": 2 * FEE, "refunds": 100_00}
    assert await balance(ama, shop) == share(100_00)
    await pay_if_due(SEVEN + DAY)
    assert parts((await payouts(ama, shop))[0]) == {"sales": 100_00, "fees": FEE}


async def test_the_next_payout_agrees(ama, paid_shop, db, monkeypatch):
    """What the page promises is what goes out"""
    shop = paid_shop
    await sell(ama, shop, db)
    for amount in (100_00, 99_00, 40_00):
        id = await sell(ama, shop, db, when=at(MONDAY, 5))
        await refund_at(at(MONDAY, 6), ama, shop, id, amount)
    page = await next_payout(ama, shop, monkeypatch, at(MONDAY, 6, 30))
    monkeypatch.undo()
    await pay_if_due(SEVEN)
    [payout] = await payouts(ama, shop)
    parts(payout)
    assert payout["amount"] == page["amount"]


async def test_money_from_a_failed_refund_comes_back(ama, paid_shop, db):
    shop = paid_shop
    id = await sell(ama, shop, db)
    first = await refund_at(at(MONDAY, 1), ama, shop, id, 30_00)
    never = await refund_at(at(MONDAY, 2), ama, shop, id, 20_00)
    await refunds.apply_result(never, FAILED)
    await pay_if_due(SEVEN)
    # The first is still on its way, and the second never counted
    [payout] = await payouts(ama, shop)
    assert parts(payout) == {"sales": 100_00, "fees": FEE, "refunds": 30_00}
    await refunds.apply_result(first, FAILED)
    await pay_if_due(SEVEN + DAY)
    newest, older = await payouts(ama, shop)
    assert parts(newest) == {"left_over": 30_00}
    assert older["refunds"] == 30_00  # as it was then


async def test_refunds_after_a_payout_that_failed(ama, shop, outbox, db):
    await add(ama, shop, outbox, {"institution": "mtn", "number": "0244120001"})
    id = await sell(ama, shop, db)
    await pay_if_due(SEVEN)
    await arrive(db)
    await refund_at(SEVEN + timedelta(hours=2), ama, shop, id, 30_00)
    await use_again(ama, shop)
    await pay_if_due(SEVEN + DAY)
    newest = (await payouts(ama, shop))[0]
    assert parts(newest) == {"left_over": share(100_00), "refunds": 30_00}


async def test_a_refund_frees_part_of_a_hold(ama, paid_shop, db, hold):
    shop = paid_shop
    id = await sell_held(ama, shop, db)
    await pay_if_due(SEVEN)
    [first] = await payouts(ama, shop)
    assert parts(first) == {"sales": 100_00, "fees": FEE, "held_back": 9_80}

    noon = SEVEN + timedelta(hours=5)
    await sell_held(ama, shop, db, 200_00)
    failing = await refund_at(noon, ama, shop, id, 50_00)
    await pay_if_due(SEVEN + DAY)
    second = parts((await payouts(ama, shop))[0])
    # Half of the first hold isn't needed any more
    assert (second["refunds"], second["released"]) == (50_00, 4_90)
    assert second["held_back"] == 19_61
    assert "left_over" not in second

    # The refund fails, so that half is held again
    await refunds.apply_result(failing, FAILED)
    await pay_if_due(SEVEN + 2 * DAY)
    third = parts((await payouts(ama, shop))[0])
    assert third == {"left_over": 50_00, "held_back": 4_90}

    await pay_if_due(SEVEN + 21 * DAY)
    last = parts((await payouts(ama, shop))[0])
    assert last == {"released": 9_80 + 19_61}
    assert await balance(ama, shop) == 0


async def test_figures_add_up_whatever_happens(ama, paid_shop, db, hold):
    """Sales, refunds at once, failures and payouts, over many days"""
    shop = paid_shop
    ids = []
    for day in range(5):
        now = SEVEN + day * DAY
        for hour in (3, 20):
            ids.append(
                await sell(
                    ama, shop, db, 90_00 + day * 7, when=now + timedelta(hours=hour - 7)
                )
            )
        with patch.object(refunds, "utc_now", lambda now=now: now):
            made = await asyncio.gather(
                *(refund(ama, shop, id, 11_00 + 13 * day) for id in ids),
                pay_if_due(now),
            )
        done = [r.json()["id"] for r in made[:-1] if r.is_success]
        for id in done[::3]:
            await refunds.apply_result(uuid.UUID(id), FAILED)
    for payout in await payouts(ama, shop):
        parts(payout)
    assert await balance(ama, shop) >= 0
    # Nothing was counted twice or forgotten
    await pay_if_due(SEVEN + 28 * DAY)
    found = await payouts(ama, shop)
    for payout in found:
        parts(payout)
    db.expire_all()
    sums = {
        name: sum(p[name] for p in found)
        for name in ("sales", "fees", "refunds", "held_back", "released", "left_over")
    }
    paid = (await db.exec(select(Payment))).all()
    made = (await db.exec(select(Refund))).all()
    assert sums["sales"] == sum(p.amount for p in paid)
    assert sums["fees"] == sum(p.fee for p in paid)
    assert sums["held_back"] == sums["released"]
    kept = sum(r.amount for r in made if r.status != "failed")
    assert sums["refunds"] - sums["left_over"] == kept == sum(p.refunded for p in paid)
    assert await balance(ama, shop) == 0


async def test_the_database_checks_the_sum(ama, paid_shop, db):
    await sell(ama, paid_shop, db)
    await pay_if_due(SEVEN)
    with pytest.raises(IntegrityError):
        await db.exec(update(Payout).values(refunds=1))
    await db.rollback()


async def test_make_payday_with_a_refund(ama, paid_shop, db):
    shop = paid_shop
    id = await sell(ama, shop, db, when=utc_now())
    await refund(ama, shop, id, 30_00)
    [payout] = await payday.pay_now()
    assert payout.refunds == 30_00
    assert (await db.exec(select(col(Refund.payout_id)))).one() == payout.id
