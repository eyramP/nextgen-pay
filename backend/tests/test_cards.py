import asyncio
import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from backend.app.core.config import settings
from backend.app.payments import service, simulator
from backend.app.payments.models import PaymentStatus
from backend.app.payments.simulator import Simulator
from backend.tests.conftest import client
from backend.tests.test_checkout import V1, code, receipt, tap  # noqa: F401
from backend.tests.test_payments import assert_books_match, later, one


async def pay(code, key=None, where="shops", **more):  # noqa: F811
    """As a customer, who chooses Card"""
    body = {"channel": "card", **({"amount": 50_00} if where == "shops" else {})}
    return await client("10.9.9.9").post(
        f"{V1}/{where}/{code}/payments",
        json=body | more,
        headers={"Idempotency-Key": key or uuid.uuid4().hex},
    )


async def choose(id: str, card: str | None):
    """On the simulated card company's page. None cancels"""
    return await client().post(
        f"{V1}/receipts/{id}/simulated-card", json={"card": card}
    )


@pytest.mark.parametrize(
    "card,brand,status,reason",
    [
        ("4242", "visa", "paid", None),
        ("4444", "mastercard", "paid", None),
        ("0002", "visa", "failed", "declined"),
        ("9995", "mastercard", "failed", "insufficient_funds"),
    ],
)
async def test_each_test_card(ama, shop, code, db, card, brand, status, reason):  # noqa: F811
    body = (await pay(code)).json()
    assert body["status"] == "pending" and body["channel"] == "card"
    assert body["simulated"] and body["simulated_card"]
    assert not body["simulated_phone"]
    assert body["customer_phone"] is None and body["card_last4"] is None

    r = await choose(body["id"], card)
    assert r.status_code == 200, r.text
    after = r.json()
    assert (after["status"], after["failure_reason"]) == (status, reason)
    assert (after["card_brand"], after["card_last4"]) == (brand, card)
    assert after["simulated_card"] is False
    assert await receipt(body["id"]) == after
    await assert_books_match(db)

    # What the shop sees
    for path in ("home", "payments"):
        seen = (await ama.get(f"{shop}/{path}")).json()["payments"][0]
        assert (seen["card_brand"], seen["card_last4"]) == (brand, card)
        assert seen["customer_phone"] is None


async def test_cancelling_on_the_card_page(code, db):  # noqa: F811
    id = (await pay(code)).json()["id"]
    body = (await choose(id, None)).json()
    assert (body["status"], body["failure_reason"]) == ("failed", "cancelled")
    assert body["card_last4"] is None
    assert (await choose(id, "4242")).json()["status"] == "failed"
    await assert_books_match(db)


async def test_leaving_the_card_page(code, db):  # noqa: F811
    """Coming back in time goes on with the same payment, later is too late"""
    id = (await pay(code, key="same-key-123")).json()["id"]
    await later(db, 60)
    again = (await pay(code, key="same-key-123")).json()
    assert again["id"] == id and again["simulated_card"] is True
    await later(db, 65)
    body = await receipt(id)
    assert (body["status"], body["failure_reason"]) == ("failed", "no_answer")
    assert body["simulated_card"] is False
    assert (await choose(id, "4242")).json()["status"] == "failed"
    await one(db)
    await assert_books_match(db)


async def test_choosing_many_times_charges_once(code, db):  # noqa: F811
    id = (await pay(code)).json()["id"]
    await asyncio.gather(*(choose(id, c) for c in ["4242", "4444", "0002", None] * 3))
    first = await receipt(id)
    assert first["status"] in ("paid", "failed")
    for card in ("4242", "0002", None):
        assert (await choose(id, card)).json() == first
    await assert_books_match(db)


async def test_an_answer_that_is_lost_is_found_again(code, db, monkeypatch):  # noqa: F811
    id = (await pay(code)).json()["id"]

    async def broken(*args):
        raise RuntimeError

    with monkeypatch.context() as m:
        m.setattr(Simulator, "check", broken)
        assert (await choose(id, "4242")).json()["status"] == "pending"
    await later(db)
    body = await receipt(id)
    assert body["status"] == "paid" and body["card_last4"] == "4242"


async def test_the_phone_cannot_answer_for_a_card_or_the_other_way(code):  # noqa: F811
    card = (await pay(code)).json()["id"]
    assert (await tap(card, True)).json()["status"] == "pending"
    phone = (await pay(code, channel="mtn", customer_phone="0244123456")).json()["id"]
    assert (await choose(phone, "4242")).json()["status"] == "pending"


async def test_a_card_pays_a_request_once(ama, shop, db):
    made = (await ama.post(f"{shop}/requests", json={"amount": 45_00})).json()["code"]
    id = (await pay(made, where="requests")).json()["id"]
    assert (await pay(made, where="requests")).status_code == 409
    await choose(id, None)
    id = (await pay(made, where="requests")).json()["id"]
    assert (await choose(id, "4444")).json()["status"] == "paid"
    assert (await pay(made, where="requests")).status_code == 409
    await assert_books_match(db)


@pytest.mark.parametrize("card", ["1234", "4242424242424242", "", 4242, "visa"])
async def test_only_test_cards_can_be_chosen(code, card):  # noqa: F811
    id = (await pay(code)).json()["id"]
    r = await choose(id, card)
    assert r.status_code == 422
    assert (await receipt(id))["status"] == "pending"


async def test_a_way_to_pay_needs_its_own_details(code):  # noqa: F811
    assert (await pay(code, customer_phone="0244123456")).status_code == 422
    for phone in ({}, {"customer_phone": None}, {"customer_phone": ""}):
        r = await pay(code, channel="mtn", **phone)
        assert r.status_code == 422
        assert r.json()["detail"][0]["loc"][-1] == "customer_phone"


async def test_a_card_number_is_never_stored(code, db):  # noqa: F811
    """Not even when someone sends one, or a provider returns too much"""
    number = "4242424242424242"
    id = (await pay(code, card_number=number)).json()["id"]
    await choose(id, "4242")
    assert number not in str((await one(db)).model_dump())
    for wrong in ("424242", "42x2"):
        with pytest.raises(DBAPIError):
            await db.exec(text(f"update payment set card_last4 = '{wrong}'"))
        await db.rollback()


async def test_the_card_page_does_not_exist_in_production(code, db, monkeypatch):  # noqa: F811
    id = (await pay(code)).json()["id"]
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    assert (await choose(id, "4242")).status_code == 404
    assert (await pay(code)).status_code == 503
    await service.check_payment(uuid.UUID(id), simulator.SIMULATOR)
    assert (await one(db)).status == PaymentStatus.PENDING
