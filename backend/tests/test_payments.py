import asyncio
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import text
from sqlmodel import select, update

from backend.app.auth.models import utc_now
from backend.app.core.config import settings
from backend.app.core.db import async_session
from backend.app.ledger import service as ledger
from backend.app.ledger.models import AccountKind, LedgerTransaction
from backend.app.merchants.models import Merchant, MerchantMember, MerchantRole
from backend.app.payments import service
from backend.app.payments.models import FailureReason, Payment, PaymentStatus
from backend.app.payments.providers import (
    ChargeResult,
    ChargeStatus,
    ProviderUnavailable,
)
from backend.app.payments.simulator import Simulator, SimulatorCharge
from backend.app.payments.tasks import run_one_round
from backend.tests.conftest import AUTH, activated, client, log_in

PAID = ChargeStatus.PAID
FAILED = ChargeStatus.FAILED


@pytest.fixture
async def shop(ama) -> str:
    merchants = (await ama.get(f"{AUTH}/me")).json()["merchants"]
    return f"/api/v1/merchants/{merchants[0]['merchant_id']}"


async def pay(who, shop, amount=100_00, phone="024 412 0000", key=None, **more):
    return await who.post(
        f"{shop}/payments",
        json={"amount": amount, "channel": "mtn", "customer_phone": phone, **more},
        headers={"Idempotency-Key": key or uuid.uuid4().hex},
    )


async def later(db, seconds: int = 0) -> int:
    """Pretend time has passed, then run the regular check"""
    past = timedelta(seconds=seconds)
    await db.exec(
        update(Payment).values(
            next_check_at=Payment.next_check_at - past - timedelta(seconds=10),
            created_at=Payment.created_at - past,
        )
    )
    await db.exec(
        update(SimulatorCharge).values(answered_at=SimulatorCharge.answered_at - past)
    )
    await db.commit()
    return await service.check_pending_payments()


async def one(db) -> Payment:
    db.expire_all()
    return (await db.exec(select(Payment))).one()


async def balance(who, shop) -> int:
    return (await who.get(f"{shop}/balance")).json()["balance"]


async def assert_books_match(db):
    """Every paid payment is in the ledger once, nothing else is, and it balances"""
    db.expire_all()
    paid = (
        await db.exec(select(Payment).where(Payment.status == PaymentStatus.PAID))
    ).all()
    keys = (await db.exec(select(LedgerTransaction.key))).all()
    assert sorted(keys) == sorted(f"payment:{p.id}" for p in paid)
    totals = await ledger.totals(db)
    assert sum(totals.values()) == 0
    assert totals.get(AccountKind.PROVIDER, 0) == sum(p.amount for p in paid)
    assert -totals.get(AccountKind.FEES, 0) == sum(p.fee for p in paid)


async def test_a_payment_from_request_to_balance(ama, shop, db):
    r = await pay(ama, shop, 740_00, description="Shea butter")
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] == "pending" and body["simulated"] is True
    assert body["customer_phone"] == "233244120000" and body["fee"] == 14_43
    assert await balance(ama, shop) == 0

    assert await later(db) == 1  # checked, but the customer has not answered yet
    assert (await one(db)).status == PaymentStatus.PENDING
    await later(db, 10)
    paid = (await ama.get(f"{shop}/payments/{body['id']}")).json()
    assert paid["status"] == "paid" and paid["completed_at"]
    assert await balance(ama, shop) == 725_57
    assert await later(db, 60) == 0  # nothing left to check
    await assert_books_match(db)


@pytest.mark.parametrize(
    "ending,seconds,reason",
    [
        ("0001", 10, "declined"),
        ("0002", 10, "insufficient_funds"),
        ("0003", 130, "no_answer"),
        ("0006", 70, "not_sent"),
    ],
)
async def test_payments_that_fail_move_no_money(
    ama, shop, db, ending, seconds, reason
):
    assert (await pay(ama, shop, phone=f"024412{ending}")).status_code == 201
    await later(db, seconds)
    payment = await one(db)
    assert payment.status == PaymentStatus.FAILED
    assert payment.failure_reason == reason
    assert await balance(ama, shop) == 0
    await assert_books_match(db)


async def test_a_lost_reply_is_not_a_failure(ama, shop, db):
    r = await pay(ama, shop, phone="0244120005")
    assert r.status_code == 201 and r.json()["status"] == "pending"
    await later(db, 10)
    assert (await one(db)).status == PaymentStatus.PAID
    await assert_books_match(db)


async def test_a_provider_that_is_down_is_asked_again(ama, shop, db, monkeypatch):
    await pay(ama, shop)

    async def down(*args):
        raise ProviderUnavailable

    with monkeypatch.context() as m:
        m.setattr(Simulator, "check", down)
        assert await later(db, 7200) == 1
        assert (await one(db)).status == PaymentStatus.PENDING
    assert await service.check_pending_payments() == 0  # not until its next turn
    await later(db, 700)
    assert (await one(db)).status == PaymentStatus.PAID


async def test_a_slow_provider_does_not_hang_the_request(ama, shop, db, monkeypatch):
    async def slow(*args):
        await asyncio.sleep(30)

    monkeypatch.setattr(Simulator, "charge", slow)
    monkeypatch.setattr(service, "PROVIDER_TIMEOUT_SECONDS", 0.05)
    r = await pay(ama, shop)
    assert r.status_code == 201 and r.json()["status"] == "pending"


async def test_an_unexpected_error_does_not_hide_a_saved_payment(
    ama, shop, db, monkeypatch
):
    real = Simulator.charge

    async def charged_then_broken(self, *args):
        await real(self, *args)
        raise RuntimeError("unexpected")

    monkeypatch.setattr(Simulator, "charge", charged_then_broken)
    r = await pay(ama, shop)
    assert r.status_code == 201 and r.json()["status"] == "pending"
    await later(db, 10)
    assert await balance(ama, shop) == 98_05


async def test_one_phone_gets_only_so_many_prompts(ama, outbox, shop, monkeypatch):
    monkeypatch.setattr(settings, "PROMPTS_PER_PHONE", 2)
    assert (await pay(ama, shop, key="first-key")).status_code == 201
    # A repeat sends no prompt, so it does not count
    assert (await pay(ama, shop, key="first-key")).status_code == 201
    assert (await pay(ama, shop, phone="+233 24 412 0000")).status_code == 201
    assert (await pay(ama, shop)).status_code == 429
    assert (await pay(ama, shop, phone="0201234567")).status_code == 201
    # Another merchant cannot get around it
    await activated(outbox, "kofi@example.com")
    kofi = await log_in(outbox, "kofi@example.com", ip="10.0.0.2")
    mine = (await kofi.get(f"{AUTH}/me")).json()["merchants"][0]["merchant_id"]
    assert (await pay(kofi, f"/api/v1/merchants/{mine}")).status_code == 429


async def test_one_broken_payment_does_not_stop_the_others(
    ama, shop, db, monkeypatch
):
    broken = (await pay(ama, shop)).json()["id"]
    await pay(ama, shop)
    real = Simulator.check

    async def check(self, reference):
        if str(reference) == broken:
            raise RuntimeError("unexpected")
        return await real(self, reference)

    monkeypatch.setattr(Simulator, "check", check)
    assert await later(db, 10) == 2
    assert await balance(ama, shop) == 98_05


async def test_only_one_round_of_checks_runs_at_a_time(monkeypatch):
    started, finish = asyncio.Event(), asyncio.Event()

    async def slow_round():
        started.set()
        await finish.wait()

    monkeypatch.setattr("backend.app.payments.tasks.check_pending_payments", slow_round)
    first = asyncio.create_task(run_one_round())
    await started.wait()
    assert await run_one_round() is False
    finish.set()
    assert await first is True
    assert await run_one_round() is True  # the lock was given back


async def test_repeating_a_request_charges_once(ama, shop, db):
    replies = await asyncio.gather(*(pay(ama, shop, key="same-key") for _ in range(10)))
    assert {r.status_code for r in replies} == {201}
    assert len({r.json()["id"] for r in replies}) == 1
    assert len((await db.exec(select(SimulatorCharge))).all()) == 1
    await later(db, 10)
    # A late repeat shows the finished payment
    assert (await pay(ama, shop, key="same-key")).json()["status"] == "paid"
    assert await balance(ama, shop) == 98_05


async def test_a_key_cannot_be_reused_for_another_payment(ama, shop):
    await pay(ama, shop, key="same-key")
    assert (await pay(ama, shop, 200_00, key="same-key")).status_code == 409


async def test_a_result_reported_many_times_at_once_counts_once(ama, shop, db):
    id = uuid.UUID((await pay(ama, shop)).json()["id"])

    async def report():
        async with async_session() as session:
            await service.apply_result(id, ChargeResult(PAID, 100_00), session)

    await asyncio.gather(*(report() for _ in range(10)))
    assert await balance(ama, shop) == 98_05
    await assert_books_match(db)


async def test_late_and_contradicting_results(ama, shop, db):
    id = uuid.UUID((await pay(ama, shop)).json()["id"])
    declined = ChargeResult(FAILED, reason=FailureReason.DECLINED)
    # Wrong amount: no money is recorded
    p = await service.apply_result(id, ChargeResult(PAID, 1_00), db)
    assert p.status == PaymentStatus.PENDING
    assert (await service.apply_result(id, declined, db)).status == "failed"
    # The money arrived after all
    p = await service.apply_result(id, ChargeResult(PAID, 100_00), db)
    assert p.status == "paid" and p.failure_reason is None
    # Paid stays paid
    assert (await service.apply_result(id, declined, db)).status == "paid"
    assert await balance(ama, shop) == 98_05
    await assert_books_match(db)


async def test_many_payments_and_checks_at_once(ama, outbox, shop, db):
    """The first sales of two shops, settled by three workers together"""
    await activated(outbox, "kofi@example.com")
    kofi = await log_in(outbox, "kofi@example.com", ip="10.0.0.2")
    mine = (await kofi.get(f"{AUTH}/me")).json()["merchants"][0]["merchant_id"]
    kofis = f"/api/v1/merchants/{mine}"
    replies = await asyncio.gather(
        *(pay(ama, shop, 10_00 + i) for i in range(30)),
        *(pay(kofi, kofis, 20_00 + i) for i in range(30)),
    )
    assert {r.status_code for r in replies} == {201}
    await db.exec(update(SimulatorCharge).values(answered_at=utc_now()))
    await db.exec(update(Payment).values(next_check_at=utc_now()))
    await db.commit()
    checked = await asyncio.gather(
        *(service.check_pending_payments() for _ in range(3))
    )
    assert sum(checked) == 60
    statuses = (await db.exec(select(Payment.status))).all()
    assert set(statuses) == {PaymentStatus.PAID}
    assert await balance(ama, shop) == sum(
        r.json()["amount"] - r.json()["fee"] for r in replies[:30]
    )
    await assert_books_match(db)


async def test_limits_hold_for_payments_made_at_once(ama, shop, db):
    assert (await pay(ama, shop, 1_000_01)).status_code == 422
    # 5,000 a day allows five of 1,000
    replies = await asyncio.gather(*(pay(ama, shop, 1_000_00) for _ in range(8)))
    assert sorted(r.status_code for r in replies) == [201] * 5 + [422] * 3
    assert "GHS 0.00 more today" in (await pay(ama, shop, 1_00)).text
    # Failed payments and yesterday's do not count
    await db.exec(text("update payment set status = 'FAILED'"))
    await db.commit()
    assert (await pay(ama, shop, 1_000_00)).status_code == 201
    await db.exec(text("update payment set created_at = created_at - interval '1 day'"))
    await db.commit()
    assert (await pay(ama, shop, 1_000_00)).status_code == 201


async def test_the_fee_is_fixed_when_the_payment_starts(ama, shop, db):
    await pay(ama, shop)
    await db.exec(update(Merchant).values(fee_bps=500))
    await db.commit()
    await later(db, 10)
    assert await balance(ama, shop) == 98_05


@pytest.mark.parametrize(
    "change",
    [
        {"amount": 99},
        {"amount": -100_00},
        {"amount": 100.5},
        {"amount": "10000"},
        {"amount": True},
        {"channel": "visa"},
        {"customer_phone": "12345"},
        {"customer_phone": "+44 7700 900123"},
        {"description": "x" * 141},
        {"description": "bad\x00text"},
    ],
)
async def test_bad_requests_are_refused(ama, shop, db, change):
    body = {"amount": 100_00, "channel": "mtn", "customer_phone": "0244123456"}
    r = await ama.post(
        f"{shop}/payments",
        json=body | change,
        headers={"Idempotency-Key": uuid.uuid4().hex},
    )
    assert r.status_code == 422
    assert (await db.exec(select(Payment))).first() is None


async def test_a_request_needs_a_key(ama, shop):
    body = {"amount": 100_00, "channel": "mtn", "customer_phone": "0244123456"}
    assert (await ama.post(f"{shop}/payments", json=body)).status_code == 422


async def test_the_list_pages_through_everything_newest_first(ama, shop):
    made = [(await pay(ama, shop, 1_00 + i)).json()["id"] for i in range(5)]
    seen, before = [], None
    while True:
        params = {"limit": 2} | ({"before": before} if before else {})
        page = (await ama.get(f"{shop}/payments", params=params)).json()
        seen += [p["id"] for p in page["payments"]]
        if not (before := page["next"]):
            break
    assert seen == made[::-1]


async def test_other_merchants_payments_are_hidden(ama, outbox, shop):
    id = (await pay(ama, shop)).json()["id"]
    await activated(outbox, "kofi@example.com")
    kofi = await log_in(outbox, "kofi@example.com", ip="10.0.0.2")
    mine = (await kofi.get(f"{AUTH}/me")).json()["merchants"][0]["merchant_id"]
    kofis = f"/api/v1/merchants/{mine}"
    for path in ("payments", "balance", f"payments/{id}"):
        assert (await kofi.get(f"{shop}/{path}")).status_code == 404
        assert (await client().get(f"{shop}/{path}")).status_code == 401
    assert (await pay(kofi, shop)).status_code == 404
    # Nor through Kofi's own shop
    assert (await kofi.get(f"{kofis}/payments/{id}")).status_code == 404
    r = await kofi.get(f"{kofis}/payments", params={"before": id})
    assert r.status_code == 404


async def test_what_each_role_may_do(ama, shop, db):
    member = (await db.exec(select(MerchantMember))).one()
    for role, request, see, balance in [
        (MerchantRole.CASHIER, 201, 200, 403),
        (MerchantRole.DEVELOPER, 403, 200, 403),
        (MerchantRole.ADMIN, 201, 200, 200),
    ]:
        member.role = role
        await db.commit()
        assert (await pay(ama, shop)).status_code == request
        assert (await ama.get(f"{shop}/payments")).status_code == see
        assert (await ama.get(f"{shop}/balance")).status_code == balance


async def test_simulated_payments_never_run_in_production(ama, shop, db, monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    assert (await pay(ama, shop)).status_code == 503
    assert (await db.exec(select(Payment))).first() is None
