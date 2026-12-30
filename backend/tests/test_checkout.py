import asyncio
import re
import uuid

import pytest
from sqlmodel import select

from backend.app.core.config import settings
from backend.app.ledger.models import LedgerTransaction
from backend.app.merchants.models import Merchant
from backend.app.payments import service, simulator
from backend.app.payments.models import Payment, PaymentStatus
from backend.app.payments.simulator import Simulator
from backend.tests.conftest import AUTH, activated, client
from backend.tests.test_payments import assert_books_match, later, one

V1 = "/api/v1"


@pytest.fixture
async def code(ama, db) -> str:
    """The code in Ama's payment link"""
    return (await db.exec(select(Merchant.code))).one()


async def pay(
    code, amount=50_00, phone="024 412 3456", key=None, ip="10.9.9.9", **more
):
    """As a customer, who has no account"""
    return await client(ip).post(
        f"{V1}/shops/{code}/payments",
        json={"amount": amount, "channel": "mtn", "customer_phone": phone, **more},
        headers={"Idempotency-Key": key or uuid.uuid4().hex},
    )


async def tap(id: str, approve: bool):
    return await client().post(
        f"{V1}/receipts/{id}/simulated-phone", json={"approve": approve}
    )


async def receipt(id: str) -> dict:
    r = await client().get(f"{V1}/receipts/{id}")
    assert r.status_code == 200, r.text
    return r.json()


async def test_every_shop_has_its_own_code(ama, outbox, db):
    await activated(outbox, "kofi@example.com")
    codes = (await db.exec(select(Merchant.code))).all()
    assert len(set(codes)) == 2
    assert all(re.fullmatch(r"[2-9a-hjkmnp-z]{8}", c) for c in codes)


async def test_strangers_learn_only_the_shops_name(code):
    r = await client().get(f"{V1}/shops/{code}")
    assert r.json() == {
        "code": code,
        "business_name": "Ama's Shop",
        "takes_payments": True,
    }


@pytest.mark.parametrize("wrong", ["zzzzzzzz", "ABCDEFGH", "a" * 50, "%00", "a'b"])
async def test_an_unknown_code(wrong):
    r = await client().get(f"{V1}/shops/{wrong}")
    assert r.status_code in (404, 422)
    assert (await pay(wrong)).status_code in (404, 422)


async def test_paying_and_approving(code, db):
    r = await pay(code, description="2 jars of shea butter")
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] == "pending"
    assert body["simulated"] is True and body["simulated_phone"] is True

    r = await tap(body["id"], True)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "paid" and r.json()["simulated_phone"] is False
    assert await receipt(body["id"]) == r.json()
    await assert_books_match(db)
    assert (await one(db)).requested_by is None


async def test_the_receipt_keeps_the_shops_business_private(code):
    body = (await pay(code)).json()
    assert set(body) == {
        "id",
        "shop",
        "request",
        "amount",
        "channel",
        "customer_phone",
        "description",
        "status",
        "failure_reason",
        "created_at",
        "completed_at",
        "refunds",
        "can_change",
        "simulated",
        "simulated_phone",
        "simulated_card",
        "card_brand",
        "card_last4",
    }
    assert body["customer_phone"] == "024 ••• 3456"
    assert set(body["shop"]) == {"code", "business_name", "takes_payments"}


async def test_declining(code, db):
    id = (await pay(code)).json()["id"]
    body = (await tap(id, False)).json()
    assert body["status"] == "failed" and body["failure_reason"] == "declined"
    await assert_books_match(db)


async def test_not_answering(code, db):
    id = (await pay(code)).json()["id"]
    await later(db, 60)
    assert (await receipt(id))["simulated_phone"] is True
    await later(db, 65)
    body = await receipt(id)
    assert body["status"] == "failed" and body["failure_reason"] == "no_answer"
    assert body["simulated_phone"] is False
    # Too late to change it
    assert (await tap(id, True)).json()["status"] == "failed"
    await assert_books_match(db)


async def test_only_the_first_tap_counts(code, db):
    id = (await pay(code)).json()["id"]
    await asyncio.gather(*(tap(id, approve) for approve in [True, False] * 5))
    first = (await receipt(id))["status"]
    assert first in ("paid", "failed")
    for approve in (True, False):
        assert (await tap(id, approve)).json()["status"] == first
    await assert_books_match(db)


async def test_an_approval_survives_a_provider_that_goes_down(code, db, monkeypatch):
    id = (await pay(code)).json()["id"]

    async def broken(*args):
        raise RuntimeError

    with monkeypatch.context() as m:
        m.setattr(Simulator, "check", broken)
        body = (await tap(id, True)).json()
        assert body["status"] == "pending" and body["simulated_phone"] is False
    await later(db)
    assert (await receipt(id))["status"] == "paid"


@pytest.mark.parametrize("ending", ["0000", "0001", "0002", "0003", "0004", "0005"])
async def test_test_numbers_answer_by_themselves(code, ending, db):
    body = (await pay(code, phone=f"024412{ending}")).json()
    assert body["simulated_phone"] is False
    assert (await tap(body["id"], True)).json()["status"] == "pending"
    assert (await db.exec(select(LedgerTransaction))).first() is None


async def test_tapping_pay_many_times_charges_once(code, db):
    replies = await asyncio.gather(*(pay(code, key="same-key-123") for _ in range(8)))
    assert {r.status_code for r in replies} == {201}
    assert len({r.json()["id"] for r in replies}) == 1
    await tap(replies[0].json()["id"], True)
    # A repeat after paying shows the paid receipt instead of asking again
    assert (await pay(code, key="same-key-123")).json()["status"] == "paid"
    await one(db)


async def test_many_receipts_at_once_do_not_run_out_of_connections(code):
    id = (await pay(code)).json()["id"]
    async with asyncio.timeout(20):
        found = await asyncio.gather(*(receipt(id) for _ in range(60)))
    assert all(r["simulated_phone"] for r in found)


async def test_the_shops_limits_stay_private(code, db):
    for amount in (900_000_00, 10**30):
        r = await pay(code, amount=amount)
        assert r.status_code == 422, r.text
        assert "limit" not in r.text.lower() and "GHS" not in r.text
    assert (await db.exec(select(Payment))).first() is None


async def test_one_visitor_can_start_only_so_many(code, monkeypatch):
    monkeypatch.setattr(settings, "CHECKOUTS_PER_VISITOR", 2)
    for expected in (201, 201, 429):
        assert (await pay(code)).status_code == expected
    # Someone else can still pay
    assert (await pay(code, ip="10.9.9.8")).status_code == 201


async def test_a_repeat_does_not_count_as_another_attempt(code, monkeypatch):
    monkeypatch.setattr(settings, "CHECKOUTS_PER_VISITOR", 1)
    first = await pay(code, key="lost-reply-1")
    again = await pay(code, key="lost-reply-1")
    assert again.status_code == 201 and again.json()["id"] == first.json()["id"]
    assert (await pay(code)).status_code == 429


async def test_a_stranger_cannot_use_up_the_shops_day(code, db):
    # The shop can take GHS 5,000 a day
    tries = await asyncio.gather(*(pay(code, amount=1_000_00) for _ in range(6)))
    assert sorted(r.status_code for r in tries) == [201, 201, 422, 422, 422, 422]
    assert (await pay(code, amount=1_000_00, ip="10.9.9.8")).status_code == 201
    # Answering one makes room again
    id = next(r.json()["id"] for r in tries if r.status_code == 201)
    await tap(id, True)
    assert (await pay(code, amount=1_000_00)).status_code == 201


async def test_the_customers_address_is_not_stored(code, db):
    await pay(code, ip="10.9.9.9")
    payment = await one(db)
    assert len(payment.visitor) == 64
    assert "10.9.9.9" not in str(payment.model_dump())


async def test_the_shop_sees_the_payment(ama, code):
    await pay(code, description="Shea butter")
    merchant = (await ama.get(f"{AUTH}/me")).json()["merchants"][0]["merchant_id"]
    page = (await ama.get(f"{V1}/merchants/{merchant}/payments")).json()
    assert [p["description"] for p in page["payments"]] == ["Shea butter"]


async def test_an_unknown_receipt():
    assert (await client().get(f"{V1}/receipts/{uuid.uuid4()}")).status_code == 404
    assert (await tap(str(uuid.uuid4()), True)).status_code == 404


async def test_the_simulated_phone_does_not_exist_in_production(code, db, monkeypatch):
    id = (await pay(code)).json()["id"]
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    assert (await tap(id, True)).status_code == 404
    assert (await pay(code)).status_code == 503
    assert await simulator.waiting_for(uuid.UUID(id)) == "phone"
    await service.check_payment(uuid.UUID(id), simulator.SIMULATOR)
    assert (await one(db)).status == PaymentStatus.PENDING
