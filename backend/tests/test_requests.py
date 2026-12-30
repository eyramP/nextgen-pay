import asyncio
import re
import uuid
from datetime import timedelta

import pytest
from loguru import logger
from sqlmodel import select, update

from backend.app.auth.models import utc_now
from backend.app.core.config import settings
from backend.app.merchants.models import Merchant, MerchantMember, MerchantRole
from backend.app.payments import service
from backend.app.payments.models import AmountRequest, Payment
from backend.app.payments.providers import ChargeResult, ChargeStatus
from backend.tests.conftest import AUTH, activated, client, log_in
from backend.tests.test_checkout import V1, tap
from backend.tests.test_payments import assert_books_match, balance, later, one
from backend.tests.test_payments import pay as sale


async def ask(who, shop, amount=45_00, note="2 jars of shea butter"):
    return await who.post(f"{shop}/requests", json={"amount": amount, "note": note})


@pytest.fixture
async def request_(ama, shop) -> dict:
    """Ama asks for GHS 45.00"""
    r = await ask(ama, shop)
    assert r.status_code == 201, r.text
    return r.json()


async def pay(code, phone="024 412 3456", key=None, ip="10.9.9.9", **more):
    """As a customer, who has no account"""
    return await client(ip).post(
        f"{V1}/requests/{code}/payments",
        json={"channel": "mtn", "customer_phone": phone, **more},
        headers={"Idempotency-Key": key or uuid.uuid4().hex},
    )


async def seen(code) -> dict:
    """What a customer sees"""
    r = await client().get(f"{V1}/requests/{code}")
    assert r.status_code == 200, r.text
    return r.json()


async def statuses(who, shop) -> list[str]:
    """What the shop sees"""
    page = (await who.get(f"{shop}/requests")).json()
    return [r["status"] for r in page["requests"]]


async def expire(db):
    await db.exec(update(AmountRequest).values(expires_at=utc_now()))
    await db.commit()


async def test_from_asking_to_paid(ama, shop, request_, db):
    code = request_["code"]
    assert re.fullmatch(r"[2-9a-hjkmnp-z]{12}", code)
    assert request_["status"] == "waiting"
    assert await seen(code) == {
        "code": code,
        "shop": {
            "code": (await db.exec(select(Merchant.code))).one(),
            "business_name": "Ama's Shop",
            "takes_payments": True,
        },
        "amount": 45_00,
        "note": "2 jars of shea butter",
        "status": "waiting",
    }

    receipt = (await pay(code)).json()
    assert receipt["amount"] == 45_00
    assert receipt["description"] == "2 jars of shea butter"
    assert receipt["request"] == code
    assert await statuses(ama, shop) == ["waiting"]
    assert (await tap(receipt["id"], True)).json()["status"] == "paid"

    assert (await seen(code))["status"] == "paid"
    assert await statuses(ama, shop) == ["paid"]
    await assert_books_match(db)
    assert await balance(ama, shop) == 45_00 - (await one(db)).fee


async def test_the_customer_cannot_change_the_amount(request_, db):
    r = await pay(request_["code"], amount=1_00, description="Nothing")
    assert r.status_code == 201
    payment = await one(db)
    assert (payment.amount, payment.description) == (45_00, "2 jars of shea butter")


async def test_only_one_of_many_customers_is_charged(ama, shop, request_, db):
    code = request_["code"]
    tries = await asyncio.gather(
        *(pay(code, phone=f"02441234{n}", ip=f"10.9.9.{n}") for n in range(10, 20))
    )
    assert sorted(r.status_code for r in tries) == [201] + [409] * 9
    assert "paying" in next(r.text for r in tries if r.status_code == 409)

    id = next(r.json()["id"] for r in tries if r.status_code == 201)
    await tap(id, True)
    r = await pay(code)
    assert r.status_code == 409
    assert "already paid" in r.json()["detail"]["message"]
    # It may be the one who paid, so it must not say they weren't charged
    assert "charged" not in r.text
    await one(db)
    await assert_books_match(db)


async def test_paying_and_approving_at_once(request_, db):
    """Others keep trying while the first is being settled"""
    code = request_["code"]
    id = (await pay(code)).json()["id"]
    replies = await asyncio.gather(tap(id, True), *(pay(code) for _ in range(8)))
    assert [r.status_code for r in replies[1:]] == [409] * 8
    await one(db)
    await assert_books_match(db)


async def test_a_failed_attempt_leaves_it_open(ama, shop, request_, db):
    code = request_["code"]
    first = (await pay(code)).json()["id"]
    await tap(first, False)
    assert (await seen(code))["status"] == "waiting"

    second = (await pay(code)).json()["id"]
    assert second != first
    await tap(second, True)
    assert await statuses(ama, shop) == ["paid"]
    await assert_books_match(db)


async def test_tapping_pay_many_times_charges_once(request_, db):
    code = request_["code"]
    replies = await asyncio.gather(*(pay(code, key="same-key-123") for _ in range(8)))
    assert {r.status_code for r in replies} == {201}
    await tap(replies[0].json()["id"], True)
    # A repeat shows the customer their own receipt, not "already paid"
    assert (await pay(code, key="same-key-123")).json()["status"] == "paid"
    await one(db)


async def test_a_key_belongs_to_one_request(ama, shop, request_):
    """Also when everything else about the two is the same"""
    other = (await ask(ama, shop)).json()["code"]
    assert (await pay(request_["code"], key="same-key-123")).status_code == 201
    assert (await pay(other, key="same-key-123")).status_code == 409


@pytest.mark.parametrize("how", ["expired", "cancelled"])
async def test_it_stops_working(ama, shop, request_, db, how):
    code = request_["code"]
    if how == "expired":
        await expire(db)
    else:
        r = await ama.post(f"{shop}/requests/{request_['id']}/cancel")
        assert r.json()["status"] == "cancelled"
    assert (await seen(code))["status"] == how
    assert await statuses(ama, shop) == [how]
    r = await pay(code)
    assert r.status_code == 410
    assert how in r.json()["detail"]["message"]
    assert (await db.exec(select(Payment))).first() is None


async def test_it_lasts_24_hours(request_, db):
    r = (await db.exec(select(AmountRequest))).one()
    assert r.expires_at - r.created_at == timedelta(hours=24)


async def test_a_payment_started_in_time_still_counts(ama, shop, request_, db):
    id = (await pay(request_["code"])).json()["id"]
    await expire(db)
    assert await statuses(ama, shop) == ["waiting"]
    await tap(id, True)
    assert await statuses(ama, shop) == ["paid"]


async def test_cancelling_while_someone_pays(ama, shop, request_, db):
    cancel = f"{shop}/requests/{request_['id']}/cancel"
    id = (await pay(request_["code"])).json()["id"]
    assert (await ama.post(cancel)).status_code == 409
    await tap(id, True)
    r = await ama.post(cancel)
    assert r.status_code == 409 and "already paid" in r.text
    assert await statuses(ama, shop) == ["paid"]


async def test_cancelling_and_paying_at_once(ama, shop, db):
    """Never both"""
    for _ in range(5):
        made = (await ask(ama, shop)).json()
        paid, cancelled = await asyncio.gather(
            pay(made["code"], ip=f"10.9.8.{_}"),
            ama.post(f"{shop}/requests/{made['id']}/cancel"),
        )
        assert (paid.status_code, cancelled.status_code) in [(201, 409), (410, 200)]


async def test_cancelling_twice(ama, shop, request_):
    cancel = f"{shop}/requests/{request_['id']}/cancel"
    first = await ama.post(cancel)
    again = await ama.post(cancel)
    assert again.status_code == 200 and again.json() == first.json()


async def test_money_that_arrives_twice_is_never_lost(request_, db):
    """A provider can say paid long after it said failed. Both are written down"""
    code = request_["code"]
    first = (await pay(code)).json()["id"]
    await tap(first, False)
    second = (await pay(code)).json()["id"]
    errors = []
    sink = logger.add(errors.append, level="ERROR")
    paid = ChargeResult(ChargeStatus.PAID, amount=45_00)
    await service.apply_result(uuid.UUID(first), paid, db)
    assert not errors
    await tap(second, True)
    logger.remove(sink)
    assert len(errors) == 1 and first in errors[0] and second in errors[0]
    assert (await seen(code))["status"] == "paid"
    await assert_books_match(db)


@pytest.mark.parametrize(
    "change",
    [
        {"amount": 99},
        {"amount": 0},
        {"amount": -45_00},
        {"amount": 45.5},
        {"amount": "4500"},
        {"amount": 10**30},
        {"amount": None},
        {"note": "a" * 141},
        {"note": "two\nlines"},
    ],
)
async def test_bad_requests_are_refused(ama, shop, change):
    r = await ama.post(f"{shop}/requests", json={"amount": 45_00, "note": "", **change})
    assert r.status_code == 422, r.text


async def test_a_request_over_the_shops_limit(ama, shop):
    r = await ask(ama, shop, amount=1_000_01)
    assert r.status_code == 422
    assert "GHS 1,000.00" in r.json()["detail"]["message"]
    assert (await ask(ama, shop, amount=1_000_00)).status_code == 201


async def test_the_shops_daily_limit_stays_private(ama, shop, db, request_):
    await db.exec(update(Merchant).values(payment_limit=50_00, daily_limit=50_00))
    await db.commit()
    assert (await sale(ama, shop, amount=10_00)).status_code == 201
    r = await pay(request_["code"])
    assert r.status_code == 422
    assert "limit" not in r.text.lower() and "GHS" not in r.text


@pytest.mark.parametrize("wrong", ["zzzzzzzzzzzz", "ABCDEFGHJKMN", "a" * 50, "%00"])
async def test_an_unknown_code(wrong):
    assert (await client().get(f"{V1}/requests/{wrong}")).status_code in (404, 422)
    assert (await pay(wrong)).status_code in (404, 422)


async def test_the_list_is_newest_first_and_says_when_there_is_more(ama, shop):
    for amount in (1_00, 2_00, 3_00):
        await ask(ama, shop, amount=amount)
    page = (await ama.get(f"{shop}/requests", params={"limit": 2})).json()
    assert [r["amount"] for r in page["requests"]] == [3_00, 2_00]
    assert page["more"] is True
    page = (await ama.get(f"{shop}/requests", params={"limit": 3})).json()
    assert len(page["requests"]) == 3 and page["more"] is False


@pytest.mark.parametrize("role", list(MerchantRole))
async def test_what_each_role_may_do(ama, shop, request_, db, role):
    await db.exec(update(MerchantMember).values(role=role))
    await db.commit()
    can = role != MerchantRole.DEVELOPER
    assert (await ama.get(f"{shop}/requests")).status_code == 200
    assert (await ask(ama, shop)).status_code == (201 if can else 403)
    r = await ama.post(f"{shop}/requests/{request_['id']}/cancel")
    assert r.status_code == (200 if can else 403)


async def test_another_shops_requests_are_hidden(ama, outbox, shop, request_):
    await activated(outbox, "kofi@example.com")
    kofi = await log_in(outbox, "kofi@example.com")
    me = (await kofi.get(f"{AUTH}/me")).json()
    his = f"{V1}/merchants/{me['merchants'][0]['merchant_id']}"
    assert (await kofi.get(f"{shop}/requests")).status_code == 404
    assert (await ask(kofi, shop)).status_code == 404
    for address in (shop, his):
        r = await kofi.post(f"{address}/requests/{request_['id']}/cancel")
        assert r.status_code == 404
    assert await statuses(kofi, his) == []
    assert await statuses(ama, shop) == ["waiting"]
    assert (await client().get(f"{shop}/requests")).status_code == 401


async def test_unanswered_attempts_open_it_again(request_, db):
    await pay(request_["code"])
    assert (await pay(request_["code"])).status_code == 409
    await later(db, 125)
    assert (await pay(request_["code"])).status_code == 201


async def test_requests_cannot_be_paid_in_production(request_, monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    assert (await pay(request_["code"])).status_code == 503
