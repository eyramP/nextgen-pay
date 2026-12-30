import asyncio
import uuid
from datetime import date, datetime, timedelta, timezone
from unittest.mock import patch

import pytest
from loguru import logger
from sqlmodel import col, select, update

from backend.app.auth.models import utc_now
from backend.app.core.config import settings
from backend.app.ledger import service as ledger
from backend.app.ledger.models import AccountKind, LedgerTransaction
from backend.app.merchants.models import MerchantMember, MerchantRole
from backend.app.merchants.service import new_merchant
from backend.app.payments.models import Payment
from backend.app.payouts import holidays as calendar
from backend.app.payouts import payday
from backend.app.payouts.models import (
    Holiday,
    Payday,
    Payout,
    PayoutFailure,
    PayoutStatus,
)
from backend.app.payouts.providers import (
    PayoutResult,
    PayoutState,
    ProviderUnavailable,
)
from backend.app.payouts.simulator import SimulatedPayouts, SimulatorPayout
from backend.app.scripts import holidays, pay_now
from backend.app.scripts.show_ledger import show_ledger
from backend.tests.conftest import client
from backend.tests.test_payments import balance, later, pay
from backend.tests.test_payout_account import add

# An ordinary week: Monday 11 to Friday 15 January 2027
MONDAY = date(2027, 1, 11)


def at(day: date, hour=0, minute=0, second=0) -> datetime:
    return datetime(
        day.year, day.month, day.day, hour, minute, second, tzinfo=timezone.utc
    )


def after(day: date, days: int) -> date:
    return day + timedelta(days=days)


SEVEN = at(MONDAY, 7)
# The evening before
EARLIER = at(after(MONDAY, -1), 18)


async def sell(who, shop, db, amount=100_00, when=EARLIER) -> str:
    """A payment that was paid at this moment"""
    id = (await pay(who, shop, amount)).json()["id"]
    await later(db, 10)
    await db.exec(
        update(Payment)
        .where(col(Payment.id) == uuid.UUID(id))
        .values(completed_at=when)
    )
    await db.commit()
    return id


async def pay_if_due(now: datetime) -> int:
    with patch.object(payday, "utc_now", lambda: now):
        return await payday.pay_if_due()


async def check_sent_payouts(now: datetime) -> int:
    with patch.object(payday, "utc_now", lambda: now):
        return await payday.check_sent_payouts()


def share(amount: int) -> int:
    return amount - (amount * 195 + 5000) // 10_000


async def arrive(db, now=SEVEN) -> int:
    """The provider has had time to finish"""
    await db.exec(
        update(SimulatorPayout).values(
            answered_at=SimulatorPayout.answered_at - timedelta(days=1)
        )
    )
    await db.commit()
    return await check_sent_payouts(now + timedelta(minutes=1))


async def payouts(who, shop) -> list[dict]:
    r = await who.get(f"{shop}/payouts")
    assert r.status_code == 200, r.text
    return r.json()["payouts"]


async def totals(db) -> dict:
    db.expire_all()
    sums = await ledger.totals(db)
    assert sum(sums.values()) == 0
    return sums


@pytest.fixture
async def paid_shop(ama, shop, outbox):
    """Ama's shop, with somewhere to send its money"""
    await add(ama, shop, outbox)
    return shop


async def test_from_sale_to_payout(ama, paid_shop, db, capsys):
    shop = paid_shop
    sold = await sell(ama, shop, db, 740_00)
    before = await totals(db)

    assert await pay_if_due(SEVEN) == 1
    [payout] = await payouts(ama, shop)
    assert payout["status"] == "sending"
    assert payout["amount"] == 725_57
    assert (payout["sales"], payout["fees"], payout["left_over"]) == (740_00, 14_43, 0)
    assert payout["payday"] == "2027-01-11"
    assert payout["simulated"] is True
    assert payout["number"] == "024 ••• 3456"
    # Gone from the balance, but still with the provider
    assert await balance(ama, shop) == 0
    sums = await totals(db)
    assert sums[AccountKind.IN_TRANSIT] == -725_57
    assert sums[AccountKind.PROVIDER] == before[AccountKind.PROVIDER]

    assert await arrive(db) == 1
    [payout] = await payouts(ama, shop)
    assert payout["status"] == "paid" and payout["completed_at"]
    sums = await totals(db)
    assert sums[AccountKind.IN_TRANSIT] == 0
    # Only our fee is left
    assert sums[AccountKind.PROVIDER] == 14_43 == -sums[AccountKind.FEES]
    assert await show_ledger()
    assert "On its way out" in capsys.readouterr().out

    page = (await ama.get(f"{shop}/payouts/{payout['id']}/payments")).json()
    assert [p["id"] for p in page["payments"]] == [sold]
    assert await arrive(db) == 0  # nothing left to check


async def test_midnight_decides(ama, paid_shop, db):
    await sell(ama, paid_shop, db, 100_00, at(MONDAY) - timedelta(microseconds=1))
    await sell(ama, paid_shop, db, 200_00, at(MONDAY))
    await pay_if_due(SEVEN)
    assert [p["amount"] for p in await payouts(ama, paid_shop)] == [share(100_00)]
    assert await balance(ama, paid_shop) == share(200_00)
    await pay_if_due(SEVEN + timedelta(days=1))
    assert [p["sales"] for p in await payouts(ama, paid_shop)] == [200_00, 100_00]


async def test_not_before_seven_but_later_if_we_were_down(ama, paid_shop, db):
    await sell(ama, paid_shop, db)
    assert await pay_if_due(SEVEN - timedelta(seconds=1)) == 0
    assert await pay_if_due(at(MONDAY, 15)) == 1


async def test_weekends_and_holidays(ama, paid_shop, db):
    await sell(ama, paid_shop, db, 100_00, at(date(2027, 3, 25), 12))
    # Good Friday, the weekend and Easter Monday
    for day in (26, 27, 28, 29):
        assert await pay_if_due(at(date(2027, 3, day), 8)) == 0
    await sell(ama, paid_shop, db, 200_00, at(date(2027, 3, 28), 12))
    assert await pay_if_due(at(date(2027, 3, 30), 7)) == 1
    [payout] = await payouts(ama, paid_shop)
    assert payout["sales"] == 300_00


async def test_once_for_each_payday_even_many_at_once(ama, paid_shop, db):
    await sell(ama, paid_shop, db)
    with patch.object(payday, "utc_now", lambda: SEVEN):
        await asyncio.gather(*(payday.pay_if_due() for _ in range(5)))
    # Money that comes back or is found later waits for the next payday
    await sell(ama, paid_shop, db)
    assert await pay_if_due(SEVEN + timedelta(hours=1)) == 0
    assert len(await payouts(ama, paid_shop)) == 1


async def test_a_run_that_stopped_halfway_goes_on(ama, paid_shop, db):
    await sell(ama, paid_shop, db)
    await pay_if_due(SEVEN)
    # As if we went down before it was marked as finished
    await db.delete((await db.exec(select(Payday))).one())
    await db.commit()
    await sell(ama, paid_shop, db)
    assert await pay_if_due(SEVEN + timedelta(minutes=1)) == 0
    assert len(await payouts(ama, paid_shop)) == 1
    assert (await db.exec(select(Payday.day))).one() == MONDAY


async def test_one_broken_shop_does_not_stop_the_others(
    ama, paid_shop, db, monkeypatch
):
    await sell(ama, paid_shop, db)
    real = payday._start

    async def broken(*args):
        raise RuntimeError("broken")

    monkeypatch.setattr(payday, "_start", broken)
    assert await pay_if_due(SEVEN) == 0
    # Not finished, so it is tried again a minute later
    monkeypatch.setattr(payday, "_start", real)
    assert await pay_if_due(SEVEN + timedelta(minutes=1)) == 1


async def test_a_small_amount_waits(ama, paid_shop, db):
    await sell(ama, paid_shop, db, 10_00)  # 9.80 after our fee
    assert await pay_if_due(SEVEN) == 0
    assert await balance(ama, paid_shop) == share(10_00)
    await sell(ama, paid_shop, db, 5_00)
    assert await pay_if_due(SEVEN + timedelta(days=1)) == 1
    [payout] = await payouts(ama, paid_shop)
    assert payout["amount"] == share(10_00) + share(5_00)
    assert payout["sales"] == 15_00


async def test_exactly_the_smallest_amount_goes_out(ama, paid_shop, db, monkeypatch):
    await sell(ama, paid_shop, db, 100_00)
    monkeypatch.setattr(settings, "SMALLEST_PAYOUT", share(100_00) + 1)
    assert await pay_if_due(SEVEN) == 0
    monkeypatch.setattr(settings, "SMALLEST_PAYOUT", share(100_00))
    assert await pay_if_due(SEVEN + timedelta(days=1)) == 1


async def test_without_an_account_everything_waits(ama, shop, db, outbox):
    await sell(ama, shop, db)
    await pay_if_due(SEVEN)
    assert await payouts(ama, shop) == []
    await add(ama, shop, outbox)
    # Not the same day: the money goes out on the next payday
    assert await pay_if_due(SEVEN + timedelta(hours=2)) == 0
    assert await pay_if_due(SEVEN + timedelta(days=1)) == 1


@pytest.mark.parametrize("ending,reason", [("0001", "account"), ("0002", "provider")])
async def test_a_failed_payout_gives_the_money_back(
    ama, shop, db, outbox, ending, reason
):
    await add(ama, shop, outbox, {"institution": "mtn", "number": f"024412{ending}"})
    await sell(ama, shop, db)
    await pay_if_due(SEVEN)
    assert await balance(ama, shop) == 0
    await arrive(db)
    [payout] = await payouts(ama, shop)
    assert (payout["status"], payout["failure_reason"]) == ("failed", reason)
    assert await balance(ama, shop) == share(100_00)
    assert (await totals(db))[AccountKind.IN_TRANSIT] == 0


async def test_money_that_came_back_is_in_the_next_payout(ama, shop, db, outbox):
    await add(ama, shop, outbox, {"institution": "mtn", "number": "0244120002"})
    await sell(ama, shop, db, 100_00)
    await pay_if_due(SEVEN)
    await arrive(db)
    await sell(ama, shop, db, 200_00, at(MONDAY, 12))
    await pay_if_due(SEVEN + timedelta(days=1))
    latest = (await payouts(ama, shop))[0]
    assert latest["left_over"] == share(100_00)
    assert latest["sales"] == 200_00
    assert latest["amount"] == share(100_00) + share(200_00)


async def test_a_lost_answer_is_asked_for_again_not_sent_again(
    ama, shop, db, outbox, monkeypatch
):
    sent = []
    real = SimulatedPayouts.send

    async def counting(self, reference, *args):
        sent.append(reference)
        return await real(self, reference, *args)

    monkeypatch.setattr(SimulatedPayouts, "send", counting)
    await add(ama, shop, outbox, {"institution": "mtn", "number": "0244120005"})
    await sell(ama, shop, db)
    await pay_if_due(SEVEN)
    assert (await payouts(ama, shop))[0]["status"] == "sending"
    await arrive(db)
    [payout] = await payouts(ama, shop)
    assert payout["status"] == "paid"
    assert [str(id) for id in sent] == [payout["id"]]


async def test_one_that_never_arrived_is_given_back_after_a_while(
    ama, shop, db, outbox
):
    await add(ama, shop, outbox, {"institution": "mtn", "number": "0244120006"})
    await sell(ama, shop, db)
    await pay_if_due(SEVEN)
    await check_sent_payouts(SEVEN + timedelta(seconds=30))
    assert (await payouts(ama, shop))[0]["status"] == "sending"
    await check_sent_payouts(SEVEN + timedelta(minutes=2))
    [payout] = await payouts(ama, shop)
    assert (payout["status"], payout["failure_reason"]) == ("failed", "not_sent")
    assert await balance(ama, shop) == share(100_00)


async def test_one_sent_late_in_a_long_run_is_not_given_back(
    ama, paid_shop, db, monkeypatch
):
    """Or the shop would get its money twice"""
    await sell(ama, paid_shop, db)
    now = [SEVEN]
    real_start, real_send = payday._start, SimulatedPayouts.send

    async def after_many_others(*args):
        now[0] = SEVEN + timedelta(minutes=3)
        return await real_start(*args)

    async def checked_meanwhile(self, *args):
        await payday._check(args[0], "simulator")
        return await real_send(self, *args)

    monkeypatch.setattr(payday, "utc_now", lambda: now[0])
    monkeypatch.setattr(payday, "_start", after_many_others)
    monkeypatch.setattr(SimulatedPayouts, "send", checked_meanwhile)
    await payday.pay_if_due()
    assert (await payouts(ama, paid_shop))[0]["status"] == "sending"


async def test_no_clear_answer_keeps_the_money_out(ama, shop, db, outbox):
    await add(ama, shop, outbox, {"institution": "mtn", "number": "0244120007"})
    await sell(ama, shop, db)
    await pay_if_due(SEVEN)
    for days in (1, 2, 3):
        await check_sent_payouts(SEVEN + timedelta(days=days))
        await pay_if_due(SEVEN + timedelta(days=days))
    assert [p["status"] for p in await payouts(ama, shop)] == ["sending"]
    assert await balance(ama, shop) == 0


async def test_a_provider_that_is_down(ama, paid_shop, db, monkeypatch):
    await sell(ama, paid_shop, db)
    await pay_if_due(SEVEN)

    async def down(*args):
        raise ProviderUnavailable

    with monkeypatch.context() as m:
        m.setattr(SimulatedPayouts, "check", down)
        await arrive(db, SEVEN + timedelta(days=1))
    assert (await payouts(ama, paid_shop))[0]["status"] == "sending"
    await arrive(db, SEVEN + timedelta(days=2))
    assert (await payouts(ama, paid_shop))[0]["status"] == "paid"


async def test_answers_that_repeat_or_change(ama, paid_shop, db):
    await sell(ama, paid_shop, db)
    await pay_if_due(SEVEN)
    payout = (await db.exec(select(Payout))).one()
    paid = PayoutResult(PayoutState.PAID, amount=payout.amount)
    failed = PayoutResult(PayoutState.FAILED, reason=PayoutFailure.ACCOUNT)
    lines: list[str] = []
    sink = logger.add(lambda line: lines.append(str(line)), level="ERROR")
    try:
        await asyncio.gather(*(payday.apply_result(payout.id, paid) for _ in range(4)))
        assert not lines
        await payday.apply_result(payout.id, failed)
    finally:
        logger.remove(sink)
    assert len(lines) == 1  # for a person to look at
    assert (await payouts(ama, paid_shop))[0]["status"] == "paid"
    assert await balance(ama, paid_shop) == 0
    keys = (await db.exec(select(LedgerTransaction.key))).all()
    assert len([k for k in keys if k.startswith("payout:")]) == 2
    await totals(db)


async def test_paid_after_we_gave_the_money_back(ama, paid_shop, db):
    """The dangerous one: it must not be hidden, and no money moves by itself"""
    await sell(ama, paid_shop, db)
    await pay_if_due(SEVEN)
    payout = (await db.exec(select(Payout))).one()
    await payday.apply_result(
        payout.id, PayoutResult(PayoutState.FAILED, reason=PayoutFailure.PROVIDER)
    )
    lines: list[str] = []
    sink = logger.add(lambda line: lines.append(str(line)), level="ERROR")
    try:
        await payday.apply_result(
            payout.id, PayoutResult(PayoutState.PAID, amount=payout.amount)
        )
    finally:
        logger.remove(sink)
    assert len(lines) == 1
    assert (await payouts(ama, paid_shop))[0]["status"] == "failed"
    assert await balance(ama, paid_shop) == share(100_00)


async def test_a_different_amount_is_left_for_a_person(ama, paid_shop, db):
    await sell(ama, paid_shop, db)
    await pay_if_due(SEVEN)
    payout = (await db.exec(select(Payout))).one()
    await payday.apply_result(payout.id, PayoutResult(PayoutState.PAID, amount=1))
    assert (await payouts(ama, paid_shop))[0]["status"] == "sending"


async def test_payments_arriving_during_the_payouts(ama, paid_shop, db):
    """The parts always add up and nothing is paid twice or lost"""
    await sell(ama, paid_shop, db, 50_00, utc_now())
    for _ in range(4):
        await pay(ama, paid_shop, 30_00)
    await asyncio.gather(
        later(db, 10), payday.pay_now(), payday.pay_now(), payday.pay_now()
    )
    await payday.pay_now()
    rows = (await db.exec(select(Payout))).all()
    for p in rows:
        assert p.amount == p.sales - p.fees + p.left_over
        assert p.left_over == 0
    assert sum(p.sales for p in rows) == 170_00
    assert await balance(ama, paid_shop) == 0
    await totals(db)


async def next_payout(who, shop, monkeypatch, now) -> dict:
    monkeypatch.setattr(payday, "utc_now", lambda: now)
    r = await who.get(f"{shop}/payouts/next")
    assert r.status_code == 200, r.text
    return r.json()


async def test_the_next_payout(ama, paid_shop, db, monkeypatch):
    await sell(ama, paid_shop, db, 100_00, EARLIER)
    await sell(ama, paid_shop, db, 200_00, at(MONDAY, 6))

    async def ask(now):
        found = await next_payout(ama, paid_shop, monkeypatch, now)
        assert found["smallest"] == 10_00
        return found["day"], found["amount"]

    # What came in after midnight waits for Tuesday
    assert await ask(at(MONDAY, 6, 30)) == ("2027-01-11", share(100_00))
    await pay_if_due(SEVEN)
    assert await ask(at(MONDAY, 8)) == ("2027-01-12", share(200_00))
    friday = after(MONDAY, 4)
    await pay_if_due(at(friday, 7))
    assert await ask(at(friday, 8)) == ("2027-01-18", 0)


async def test_the_next_payout_skips_a_holiday(ama, paid_shop, monkeypatch):
    found = await next_payout(ama, paid_shop, monkeypatch, at(date(2027, 3, 26), 9))
    assert found["day"] == "2027-03-30"


async def test_paging_through_payouts(ama, paid_shop, db):
    for day in range(3):
        await sell(ama, paid_shop, db, when=EARLIER + timedelta(days=day))
        await pay_if_due(SEVEN + timedelta(days=day))
    first = (await ama.get(f"{paid_shop}/payouts?limit=2")).json()
    assert [p["payday"] for p in first["payouts"]] == ["2027-01-13", "2027-01-12"]
    rest = (await ama.get(f"{paid_shop}/payouts?limit=2&before={first['next']}")).json()
    assert [p["payday"] for p in rest["payouts"]] == ["2027-01-11"]
    assert rest["next"] is None


@pytest.mark.parametrize(
    "role,status", [("admin", 200), ("developer", 403), ("cashier", 403)]
)
async def test_who_sees_payouts(ama, paid_shop, db, role, status):
    await sell(ama, paid_shop, db)
    await pay_if_due(SEVEN)
    id = (await payouts(ama, paid_shop))[0]["id"]
    await db.exec(update(MerchantMember).values(role=MerchantRole(role)))
    await db.commit()
    for path in ("payouts", "payouts/next", f"payouts/{id}/payments"):
        assert (await ama.get(f"{paid_shop}/{path}")).status_code == status


async def test_another_shops_payouts(ama, paid_shop, db):
    await sell(ama, paid_shop, db)
    await pay_if_due(SEVEN)
    id = (await payouts(ama, paid_shop))[0]["id"]
    other = new_merchant("Kofi's Shop")
    db.add(other)
    await db.commit()
    theirs = f"/api/v1/merchants/{other.id}"
    assert (await ama.get(f"{theirs}/payouts")).status_code == 404
    assert (await ama.get(f"{theirs}/payouts/next")).status_code == 404
    # A payout of one of my shops, asked for under another of mine
    me = (await db.exec(select(MerchantMember.user_id))).one()
    db.add(MerchantMember(user_id=me, merchant_id=other.id, role=MerchantRole.OWNER))
    await db.commit()
    assert (await ama.get(f"{theirs}/payouts/{id}/payments")).status_code == 404
    assert (await ama.get(f"{theirs}/payouts?before={id}")).status_code == 404
    assert (await client().get(f"{paid_shop}/payouts")).status_code == 401


async def test_make_payday(ama, paid_shop, db, capsys):
    """For demos: today's money too, and again and again"""
    for _ in range(2):
        await pay(ama, paid_shop)
        await later(db, 10)
        await pay_now.main()
        assert "GHS 98.05" in capsys.readouterr().out
    found = await payouts(ama, paid_shop)
    assert [p["amount"] for p in found] == [share(100_00)] * 2
    assert {p["payday"] for p in found} == {None}
    # It does not use up a real payday
    assert (await db.exec(select(Payday))).all() == []
    await pay_now.main()
    assert "Nothing to pay out" in capsys.readouterr().out


async def test_never_in_production(ama, paid_shop, db, monkeypatch):
    await sell(ama, paid_shop, db)
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    assert await pay_if_due(SEVEN) == 0
    with pytest.raises(SystemExit):
        await pay_now.main()
    assert (await db.exec(select(Payout))).all() == []


async def test_changing_the_holidays(db, capsys, monkeypatch):
    monkeypatch.setattr(calendar, "utc_now", lambda: SEVEN)
    day = date(2027, 10, 13)
    try:
        await holidays.add(day, "A new holiday")
        await holidays.add(day, "Another name")
        await holidays.show()
        out = capsys.readouterr().out
        assert "Another name" in out and "A new holiday" not in out
    finally:
        await holidays.remove(day)
    assert await db.get(Holiday, day) is None
    with pytest.raises(SystemExit):
        await holidays.remove(day)


async def test_a_missing_year_of_holidays_is_reported(db):
    lines: list[str] = []
    sink = logger.add(lambda line: lines.append(str(line)), level="ERROR")
    try:
        await pay_if_due(at(date(2027, 11, 30), 7))
        assert not lines
        await pay_if_due(at(date(2027, 12, 1), 7))
        await pay_if_due(at(date(2027, 12, 1), 7, 1))
    finally:
        logger.remove(sink)
    assert len(lines) == 1 and "2028" in lines[0]


async def test_the_background_jobs(ama, paid_shop, db, monkeypatch):
    from backend.app.payouts import tasks

    await sell(ama, paid_shop, db)
    monkeypatch.setattr(payday, "utc_now", lambda: SEVEN)
    await tasks.pay_shops()
    await arrive(db)
    assert (await payouts(ama, paid_shop))[0]["status"] == PayoutStatus.PAID
