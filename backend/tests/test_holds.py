"""A new shop's first 30 days: 10% of its share is held for 7 days"""

import asyncio
import uuid
from datetime import date, timedelta
from unittest.mock import patch

import pytest
from sqlmodel import select, update

from backend.app.core.config import Settings, settings
from backend.app.merchants.models import Merchant, MerchantKind
from backend.app.payments import service
from backend.app.payments.models import Payment
from backend.app.payments.providers import ChargeResult, ChargeStatus
from backend.app.payouts import payday
from backend.app.payouts.models import PayoutAccount
from backend.tests.conftest import client
from backend.tests.test_payments import balance, later, pay
from backend.tests.test_payout_account import add
from backend.tests.test_payouts import (
    MONDAY,
    SEVEN,
    after,
    arrive,
    at,
    next_payout,
    pay_if_due,
    payouts,
    share,
    totals,
)

DAY = timedelta(days=1)
SUNDAY = after(MONDAY, -1)


@pytest.fixture(autouse=True)
def hold(no_hold, monkeypatch):
    monkeypatch.setattr(
        settings, "HOLD_PERCENT", Settings.model_fields["HOLD_PERCENT"].default
    )


@pytest.fixture
async def paid_shop(ama, shop, outbox):
    await add(ama, shop, outbox)
    return shop


async def sell(who, shop, db, amount=100_00, when=at(SUNDAY, 18)) -> Payment:
    """A payment that the provider confirms at this moment"""
    id = uuid.UUID((await pay(who, shop, amount)).json()["id"])
    with patch.object(service, "utc_now", lambda: when):
        await service.apply_result(
            id, ChargeResult(ChargeStatus.PAID, amount=amount), db
        )
    return await db.get(Payment, id, populate_existing=True)


def held(amount: int) -> int:
    return share(amount) // 10


def adds_up(payout: dict) -> bool:
    return payout["amount"] == (
        payout["sales"]
        - payout["fees"]
        - payout["held_back"]
        + payout["released"]
        + payout["left_over"]
    )


def test_the_settings():
    fields = Settings.model_fields
    assert fields["HOLD_PERCENT"].default == 10
    assert fields["HOLD_NEW_SHOP_DAYS"].default == 30
    assert fields["HOLD_DAYS"].default == 7


@pytest.mark.parametrize("kind", list(MerchantKind))
async def test_held_for_seven_days_and_then_paid_out(ama, paid_shop, db, kind):
    await db.exec(update(Merchant).values(kind=kind))
    await db.commit()
    shop = paid_shop
    payment = await sell(ama, shop, db)
    assert payment.held == held(100_00) == 9_80
    assert payment.held_until == at(after(SUNDAY, 7), 18)

    await pay_if_due(SEVEN)
    [first] = await payouts(ama, shop)
    assert first["amount"] == share(100_00) - 9_80
    assert (first["held_back"], first["released"], first["left_over"]) == (9_80, 0, 0)
    assert adds_up(first)
    # Still the shop's money
    assert await balance(ama, shop) == 9_80

    await sell(ama, shop, db, 50_00, at(after(MONDAY, 6), 12))
    # Sunday at 18:00 is over by Monday
    assert await pay_if_due(SEVEN + 7 * DAY) == 1
    second = (await payouts(ama, shop))[0]
    assert (second["held_back"], second["released"]) == (held(50_00), 9_80)
    assert second["left_over"] == 0
    assert adds_up(second)
    await arrive(db, SEVEN + 7 * DAY)
    assert await balance(ama, shop) == held(50_00)
    await totals(db)
    # What an earlier payout says never changes
    assert (await payouts(ama, shop))[1] | {
        "status": 0,
        "completed_at": 0,
    } == first | {"status": 0, "completed_at": 0}


async def test_only_the_first_thirty_days(ama, shop, db):
    start = at(MONDAY, 12)
    end = start + 30 * DAY
    second = timedelta(seconds=1)
    amounts = [
        (await sell(ama, shop, db, 100_00, when)).held
        for when in (start, end - second, end, end + DAY)
    ]
    assert amounts == [9_80, 9_80, 0, 0]
    assert (await sell(ama, shop, db, 100_00, end)).held_until is None


async def test_payments_that_did_not_arrive_do_not_start_the_days(ama, shop, db):
    id = uuid.UUID((await pay(ama, shop)).json()["id"])
    with patch.object(service, "utc_now", lambda: at(MONDAY) - 60 * DAY):
        await service.apply_result(id, ChargeResult(ChargeStatus.FAILED), db)
    assert (await sell(ama, shop, db)).held == 9_80


async def test_the_amount_stays_as_it_was_when_paid(ama, paid_shop, db, monkeypatch):
    await sell(ama, paid_shop, db)
    monkeypatch.setattr(settings, "HOLD_PERCENT", 50)
    monkeypatch.setattr(settings, "HOLD_DAYS", 100)
    await pay_if_due(SEVEN)
    assert (await payouts(ama, paid_shop))[0]["held_back"] == 9_80
    assert (await sell(ama, paid_shop, db)).held == share(100_00) // 2


async def test_payments_from_before_have_no_hold(ama, paid_shop, db):
    await sell(ama, paid_shop, db)
    await db.exec(update(Payment).values(held=0, held_until=None))
    await db.commit()
    await pay_if_due(SEVEN)
    [payout] = await payouts(ama, paid_shop)
    assert payout["amount"] == share(100_00)
    assert payout["held_back"] == 0


@pytest.mark.parametrize(
    "paid_at,released",
    [(at(MONDAY, 7), True), (at(MONDAY, 7, 0, 1), False), (at(MONDAY, 5), True)],
)
async def test_released_at_seven_on_the_payday(ama, paid_shop, db, paid_at, released):
    await sell(ama, paid_shop, db, 200_00, paid_at)
    await pay_if_due(SEVEN + DAY)
    await pay_if_due(SEVEN + 7 * DAY)
    found = await payouts(ama, paid_shop)
    assert [p["released"] for p in found] == ([19_61, 0] if released else [0])


async def test_a_hold_that_ended_before_the_first_payout(ama, shop, db, outbox):
    """It was never held back from anything, so it isn't released either"""
    await sell(ama, shop, db)
    await sell(ama, shop, db, 50_00, at(after(MONDAY, 5), 12))
    await add(ama, shop, outbox)
    await pay_if_due(SEVEN + 8 * DAY)
    [payout] = await payouts(ama, shop)
    assert (payout["held_back"], payout["released"]) == (held(50_00), 0)
    assert adds_up(payout) and payout["left_over"] == 0


async def test_a_failed_payout_does_not_hold_or_release_twice(ama, paid_shop, db):
    await sell(ama, paid_shop, db)
    await pay_if_due(SEVEN)
    await arrive(db)
    number = (await db.exec(select(PayoutAccount.number))).one()
    await db.exec(update(PayoutAccount).values(number="233244120002"))
    await db.commit()
    await sell(ama, paid_shop, db, 100_00, at(after(MONDAY, 6), 12))
    monday = SEVEN + 7 * DAY
    await pay_if_due(monday)
    await arrive(db, monday)
    failed = (await payouts(ama, paid_shop))[0]
    assert (failed["status"], failed["released"]) == ("failed", 9_80)

    await db.exec(update(PayoutAccount).values(number=number))
    await db.commit()
    await pay_if_due(monday + DAY)
    again = (await payouts(ama, paid_shop))[0]
    assert (again["sales"], again["held_back"], again["released"]) == (0, 0, 0)
    assert again["left_over"] == again["amount"] == failed["amount"]
    assert await balance(ama, paid_shop) == 9_80


async def test_too_little_without_what_is_held(ama, paid_shop, db):
    await sell(ama, paid_shop, db, 11_00)  # 10.79, and 9.72 without the hold
    assert await pay_if_due(SEVEN) == 0
    # Nothing was marked as held back or released on the way
    assert await pay_if_due(SEVEN + 7 * DAY) == 1
    [payout] = await payouts(ama, paid_shop)
    assert (payout["amount"], payout["held_back"], payout["released"]) == (10_79, 0, 0)


async def test_what_the_page_shows(ama, paid_shop, db, monkeypatch):
    async def ask(now):
        found = await next_payout(ama, paid_shop, monkeypatch, now)
        return found["amount"], found["hold"]

    nothing = {"amount": 0, "percent": 10, "days": 7, "new_shop_days": 30}
    assert await ask(at(MONDAY, 6)) == (0, nothing | {"releases": []})

    await sell(ama, paid_shop, db, 100_00, at(after(MONDAY, -3), 18))  # Friday
    await sell(ama, paid_shop, db, 200_00, at(SUNDAY, 5))
    await sell(ama, paid_shop, db, 300_00, at(MONDAY, 5))  # after midnight
    holds = nothing | {
        "amount": 9_80 + 19_61 + 29_41,
        # Friday evening and Sunday morning both end on the weekend
        "releases": [{"day": "2027-01-18", "amount": 9_80 + 19_61 + 29_41}],
    }
    ready = share(100_00) - 9_80 + share(200_00) - 19_61
    assert await ask(at(MONDAY, 6)) == (ready, holds)
    await pay_if_due(SEVEN)
    assert (await payouts(ama, paid_shop))[0]["amount"] == ready

    # Today's payment is in Tuesday's payout, without what is held of it
    assert await ask(at(MONDAY, 9)) == (share(300_00) - 29_41, holds)
    await sell(ama, paid_shop, db, 100_00, at(MONDAY, 12))
    _, hold = await ask(at(MONDAY, 13))
    assert hold["releases"][1:] == [{"day": "2027-01-19", "amount": 9_80}]

    # Next Monday is the next payday, so they are ready and no longer held
    await pay_if_due(SEVEN + 4 * DAY)
    amount, hold = await ask(at(after(MONDAY, 4), 9))
    assert amount == 9_80 + 19_61 + 29_41
    assert hold["amount"] == 9_80


async def test_releases_skip_holidays(ama, shop, db, monkeypatch):
    # Seven days later is Good Friday
    await sell(ama, shop, db, 100_00, at(date(2027, 3, 19), 5))
    found = await next_payout(ama, shop, monkeypatch, at(date(2027, 3, 19), 9))
    assert found["hold"]["releases"] == [{"day": "2027-03-30", "amount": 9_80}]


async def test_make_payday_acts_out_the_next_morning(ama, paid_shop, db, monkeypatch):
    """At 7:00 on the next payday, so a hold that ends by then is released"""
    now = at(after(MONDAY, 4), 12)  # Friday
    await sell(ama, paid_shop, db, 200_00, now - 7 * DAY + timedelta(hours=1))
    await sell(ama, paid_shop, db, 100_00, now - 3 * DAY)
    monkeypatch.setattr(payday, "utc_now", lambda: now)
    await pay_if_due(at(after(MONDAY, 4), 8))
    [real] = await payouts(ama, paid_shop)
    assert real["released"] == 0
    await sell(ama, paid_shop, db, 50_00, now - timedelta(hours=1))
    [demo] = await payday.pay_now()
    assert (demo.held_back, demo.released) == (held(50_00), 19_61)
    assert demo.payday is None


async def test_payments_during_payouts(ama, paid_shop, db):
    """Whatever the order, the parts add up and only the holds stay behind"""
    for _ in range(5):
        await pay(ama, paid_shop, 30_00)
    await asyncio.gather(later(db, 10), payday.pay_now(), payday.pay_now())
    await payday.pay_now()
    found = await payouts(ama, paid_shop)
    assert all(adds_up(p) and p["left_over"] == 0 for p in found)
    assert sum(p["sales"] for p in found) == 150_00
    assert await balance(ama, paid_shop) == 5 * held(30_00)
    await totals(db)


async def test_another_shops_hold(ama, shop):
    assert (await client().get(f"{shop}/payouts/next")).status_code == 401
