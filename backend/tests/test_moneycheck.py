"""What providers hold must be what our ledger says, apart from what is under way"""

import asyncio
import uuid
from contextlib import contextmanager
from datetime import timedelta
from unittest.mock import patch

import pytest
from loguru import logger
from sqlmodel import col, func, select, update

from backend.app.auth.models import utc_now
from backend.app.core.celery_app import celery_app
from backend.app.core.config import settings
from backend.app.core.db import async_session
from backend.app.ledger import service as ledger
from backend.app.ledger.models import LedgerTransaction
from backend.app.moneycheck import service, tasks
from backend.app.moneycheck.models import MoneyCheck
from backend.app.payments.models import Payment, PaymentStatus, Refund
from backend.app.payments.providers import ProviderUnavailable
from backend.app.payments.simulator import Simulator, SimulatorCharge, SimulatorRefund
from backend.app.payouts import payday
from backend.app.payouts.models import Payout, PayoutStatus
from backend.app.payouts.simulator import SimulatedPayouts, SimulatorPayout
from backend.app.scripts.show_ledger import show_ledger
from backend.tests.test_payments import balance, later, pay
from backend.tests.test_payout_account import add
from backend.tests.test_payouts import MONDAY, at, sell
from backend.tests.test_refunds import refund, settle

SIM = "simulator"
DAY = timedelta(days=1)
SIX = at(MONDAY, 6)


async def compare() -> service.Comparison:
    [name] = await service.providers()
    return await service.compare(name)


@contextmanager
def logs(level="WARNING"):
    lines: list[str] = []
    sink = logger.add(lambda line: lines.append(str(line)), level=level, diagnose=False)
    try:
        yield lines
    finally:
        logger.remove(sink)


async def check_at(now) -> int:
    with patch.object(service, "utc_now", lambda: now):
        return await service.check_if_due()


async def finish(db, table) -> None:
    """The provider is done, but we have not asked yet"""
    await db.exec(update(table).values(answered_at=utc_now() - timedelta(seconds=1)))
    await db.commit()


async def missing(db, amount: int) -> None:
    """The provider has this much less than it should"""
    charge = select(SimulatorCharge.reference).limit(1).scalar_subquery()
    await db.exec(
        update(SimulatorCharge)
        .where(col(SimulatorCharge.reference) == charge)
        .values(amount=SimulatorCharge.amount - amount)
    )
    await db.commit()


async def checks(db) -> list[MoneyCheck]:
    db.expire_all()
    return list((await db.exec(select(MoneyCheck).order_by(MoneyCheck.day))).all())


async def test_nothing_happened_yet(db):
    found = await compare()
    assert (found.provider, found.held, found.recorded) == (SIM, 0, 0)
    assert found.difference == found.under_way == found.late == 0


async def test_payments_refunds_and_payouts_agree(ama, shop, outbox, db):
    await add(ama, shop, outbox)
    first = await sell(ama, shop, db, 100_00, when=utc_now())
    await sell(ama, shop, db, 200_00, when=utc_now())
    await pay(ama, shop, 70_00, phone="0244120001")  # declined
    await refund(ama, shop, first, 30_00)
    await refund(ama, shop, first, 10_91)  # fails
    await settle(db)
    await later(db, 10)
    assert (await compare()).held == 270_00

    [payout] = await payday.pay_now()
    await finish(db, SimulatorPayout)
    await db.exec(update(Payout).values(next_check_at=utc_now()))
    await db.commit()
    await payday.check_sent_payouts()
    found = await compare()
    assert found.held == found.recorded == 270_00 - payout.amount
    assert found.under_way == 0


@pytest.mark.parametrize("answered", [False, True])
async def test_a_payment_under_way_is_no_alarm(ama, shop, db, answered):
    await sell(ama, shop, db)
    await pay(ama, shop, 70_00)
    if answered:
        await finish(db, SimulatorCharge)
    found = await compare()
    assert (found.held, found.recorded, found.under_way) == (100_00, 100_00, 1)


@pytest.mark.parametrize("answered", [False, True])
async def test_a_refund_under_way_is_no_alarm(ama, shop, db, answered):
    id = await sell(ama, shop, db)
    await refund(ama, shop, id, 30_00)
    if answered:
        await finish(db, SimulatorRefund)
    found = await compare()
    assert (found.held, found.recorded, found.under_way) == (100_00, 100_00, 1)


@pytest.mark.parametrize("answered", [False, True])
async def test_a_payout_under_way_is_no_alarm(ama, shop, outbox, db, answered):
    await add(ama, shop, outbox)
    await sell(ama, shop, db, when=utc_now())
    await payday.pay_now()
    if answered:
        await finish(db, SimulatorPayout)
    found = await compare()
    assert (found.held, found.recorded, found.under_way) == (100_00, 100_00, 1)


async def test_a_payout_that_waits_for_our_staff(ama, shop, outbox, db, monkeypatch):
    """It was never sent, so there is nothing to leave out"""
    monkeypatch.setattr(settings, "CHECK_PAYOUTS_ABOVE", 50_00)
    await add(ama, shop, outbox)
    await sell(ama, shop, db, when=utc_now())
    [payout] = await payday.pay_now()
    assert payout.status == PayoutStatus.WAITING
    found = await compare()
    assert (found.difference, found.under_way) == (0, 0)


async def test_what_was_recorded_after_the_moment_is_left_out(ama, shop, db):
    """The provider was done before the moment, and we heard just after it"""
    await sell(ama, shop, db)
    await sell(ama, shop, db, 70_00)
    moment = utc_now() - timedelta(minutes=5)
    await db.exec(
        update(SimulatorCharge).values(answered_at=moment - timedelta(seconds=1))
    )
    await db.commit()
    with patch.object(service, "utc_now", lambda: moment):
        found = await compare()
    assert (found.held, found.recorded, found.difference) == (0, 0, 0)


async def test_a_change_during_the_check_is_no_alarm(ama, shop, db):
    """A payment is recorded between reading our side and asking the provider"""
    await sell(ama, shop, db)
    await pay(ama, shop, 70_00)
    ask = Simulator.moved

    async def slow(self, until, leaving_out):
        await later(db, 10)
        return await ask(self, until, leaving_out)

    with patch.object(Simulator, "moved", slow):
        assert (await compare()).difference == 0
    assert (await compare()).held == 170_00


async def test_no_alarm_while_much_happens_at_once(ama, shop, db):
    first = await sell(ama, shop, db)
    for _ in range(5):
        await pay(ama, shop, 20_00)
    found = await asyncio.gather(
        later(db, 10),
        *(refund(ama, shop, first, 5_00) for _ in range(3)),
        *(compare() for _ in range(6)),
    )
    assert [c.difference for c in found[4:]] == [0] * 6


@pytest.mark.parametrize("amount", [40_00, -3])
async def test_a_real_difference_is_logged(ama, shop, db, amount):
    await sell(ama, shop, db)
    await missing(db, amount)
    with logs("ERROR") as lines:
        assert await check_at(SIX) == 1
    [line] = lines
    size, word = ("GHS 40.00", "less") if amount > 0 else ("GHS 0.03", "more")
    assert f"{size} {word} than our ledger" in line and SIM in line
    [saved] = await checks(db)
    assert (saved.held, saved.recorded) == (100_00 - amount, 100_00)


async def test_paid_for_a_payment_we_think_failed(ama, shop, db):
    """Money we would otherwise never hear about"""
    await pay(ama, shop, 70_00)
    await finish(db, SimulatorCharge)
    await db.exec(update(Payment).values(status=PaymentStatus.FAILED))
    await db.commit()
    found = await compare()
    assert (found.held, found.recorded, found.difference) == (70_00, 0, 70_00)


async def test_nothing_is_corrected_or_stopped(ama, shop, outbox, db):
    await add(ama, shop, outbox)
    await sell(ama, shop, db, when=utc_now())
    await missing(db, 40_00)
    entries = select(func.count()).select_from(LedgerTransaction)
    before = (await balance(ama, shop), (await db.exec(entries)).one())
    await check_at(SIX)
    assert (await balance(ama, shop), (await db.exec(entries)).one()) == before
    assert len(await payday.pay_now()) == 1


async def test_nothing_private_in_the_report(ama, shop, outbox, db, capsys):
    await add(ama, shop, outbox)
    id = await sell(ama, shop, db)
    await refund(ama, shop, id, 10_97)
    await db.exec(update(Refund).values(created_at=utc_now() - 2 * DAY))
    await missing(db, 40_00)
    merchant = shop.rsplit("/", 1)[1]
    with logs("DEBUG") as lines:
        await check_at(SIX)
    assert not await show_ledger()
    report = "".join(lines) + capsys.readouterr().out
    assert "GHS 40.00" in report
    for private in ("Ama", "Mensah", "024", "23324", "@", merchant):
        assert private not in report


# Every day


async def test_once_a_day_from_six(ama, shop, db):
    await sell(ama, shop, db)
    await missing(db, 40_00)
    assert await check_at(SIX - timedelta(seconds=1)) == 0
    with logs() as lines:
        # One clock for all four, or it would not be put back
        with patch.object(service, "utc_now", lambda: SIX):
            assert (
                sum(await asyncio.gather(*(service.check_if_due() for _ in range(4))))
                == 1
            )
        assert await check_at(SIX + timedelta(hours=9)) == 0
        assert len(lines) == 1
        # Again the next day, also at the weekend, until it is solved
        assert await check_at(SIX + 5 * DAY + timedelta(hours=8)) == 1
        assert len(lines) == 2
    assert [c.day for c in await checks(db)] == [MONDAY, MONDAY + 5 * DAY]


async def test_no_answer_is_tried_again(ama, shop, db):
    await sell(ama, shop, db)

    async def lost(*_):
        raise ProviderUnavailable("Simulated")

    for provider in (Simulator, SimulatedPayouts):
        with patch.object(provider, "moved", lost), logs() as lines:
            assert await check_at(SIX) == 0
        [line] = lines
        assert "WARNING" in line
    assert await checks(db) == []
    assert await check_at(SIX + timedelta(minutes=10)) == 1


async def test_what_is_under_way_for_too_long_is_mentioned(ama, shop, db):
    """Left out of the comparison, so nobody would know otherwise"""
    id = await sell(ama, shop, db)
    await refund(ama, shop, id, 30_97)  # never answers
    now = utc_now()
    assert (await compare()).late == 0
    await db.exec(update(Refund).values(created_at=now - DAY - timedelta(minutes=1)))
    await db.commit()
    found = await compare()
    assert (found.difference, found.under_way, found.late) == (0, 1, 1)


def test_the_job_runs_by_itself():
    names = {entry["task"] for entry in celery_app.conf.beat_schedule.values()}
    assert tasks.check_money_task.name in names


# make ledger


async def test_make_ledger_agrees(ama, shop, db, capsys):
    await sell(ama, shop, db)
    await pay(ama, shop, 70_00)
    assert await show_ledger()
    out = capsys.readouterr().out
    assert "The ledger balances" in out
    assert "simulator holds what it should" in out and "1 under way" in out


async def test_make_ledger_shows_a_difference(ama, shop, db, capsys):
    await sell(ama, shop, db)
    await missing(db, 40_00)
    assert not await show_ledger()
    out = capsys.readouterr().out
    assert "GHS 40.00 LESS" in out.upper()
    assert await checks(db) == []  # only the daily job saves


async def test_make_ledger_without_an_answer(ama, shop, db, capsys):
    async def lost(*_):
        raise ProviderUnavailable("Simulated")

    with patch.object(Simulator, "moved", lost):
        assert not await show_ledger()
    assert "did not answer" in capsys.readouterr().out


async def test_the_ledger_at_a_moment(db):
    now = utc_now()
    ids = [uuid.uuid4() for _ in range(3)]
    for id in ids:
        await ledger.record(
            f"payout:{id}:paid",
            {ledger.provider_account(SIM): 5, ledger.FEES: -5},
            db,
        )
    await db.commit()
    async with async_session() as session:
        assert await ledger.held_by(SIM, now, session) == (0, set(ids))
        assert await ledger.held_by(SIM, utc_now(), session) == (15, set())
        assert await ledger.held_by("other", now, session) == (0, set())
