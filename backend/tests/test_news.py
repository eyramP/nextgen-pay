"""The list behind the bell. It works without Firebase, so most tests have none"""

import asyncio
import uuid
from datetime import timedelta

import pytest
from sqlmodel import select, update

from backend.app.auth.models import User, utc_now
from backend.app.core.config import settings
from backend.app.core.db import async_session
from backend.app.merchants.models import Merchant, MerchantMember, MerchantRole
from backend.app.merchants.service import new_merchant
from backend.app.notifications import news as the_list
from backend.app.notifications import service
from backend.app.notifications.models import Kind, NewsItem
from backend.app.notifications.tasks import forget_old_news_task, send_notification_task
from backend.app.payments import service as payments
from backend.app.payments.models import Payment, PaymentStatus
from backend.app.payments.providers import ChargeResult, ChargeStatus
from backend.tests.conftest import AUTH, activated, client, log_in
from backend.tests.test_notifications import sale
from backend.tests.test_payments import later, pay
from backend.tests.test_payout_account import set_role

API = "/api/v1/notifications"


async def news(who) -> dict:
    r = await who.get(API)
    assert r.status_code == 200, r.text
    return r.json()


async def see(who, up_to) -> dict:
    r = await who.post(f"{API}/seen", json={"up_to": up_to})
    assert r.status_code == 200, r.text
    return r.json()


async def join(outbox, db, email, role=MerchantRole.CASHIER, shop_of="ama@example.com"):
    """Someone who works in that person's shop, and nowhere else"""
    await activated(outbox, email)
    people = select(MerchantMember).join(User, User.id == MerchantMember.user_id)
    boss = (await db.exec(people.where(User.email == shop_of))).one()
    member = (await db.exec(people.where(User.email == email))).one()
    member.merchant_id = boss.merchant_id
    member.role = role
    member.created_at = utc_now()
    await db.commit()
    return await log_in(outbox, email)


async def recorded(db, count, shop, **more) -> None:
    """Many at once, a second apart. The last one is the newest"""
    for i in range(count):
        details = {
            "merchant_id": uuid.UUID(shop.split("/")[-1]),
            "event": service.Event.PAYMENT_RECEIVED.value,
            "about": uuid.uuid4(),
            "amount": 1_00 + i,
            "simulated": True,
            "created_at": utc_now() - timedelta(seconds=count - i),
        }
        db.add(NewsItem(**details | more))
    await db.exec(
        update(MerchantMember).values(created_at=utc_now() - timedelta(days=200))
    )
    await db.commit()


# What is in it


async def test_a_payment_is_in_the_list(ama, shop, db):
    assert await news(ama) == {"new": 0, "up_to": None, "news": []}
    await sale(ama, shop, db)
    found = await news(ama)
    assert found["new"] == 1
    [item] = found["news"]
    assert item["title"] == "GHS 50.00 received"
    assert item["simulated"] is True
    assert item["path"] == "/dashboard/payments"
    assert item["shop"] is None
    assert item["new"] is True
    assert found["up_to"] == item["created_at"]


async def test_nothing_private(ama, shop, db):
    r = await pay(ama, shop, 50_00, description="Shea butter for Kofi")
    assert r.status_code == 201
    await later(db, 10)
    text = (await ama.get(API)).text
    assert "received" in text
    for private in ("4120000", "412 0000", "Kofi", "Shea", "Ama", "mtn"):
        assert private not in text


async def test_only_paid_payments(ama, shop, db):
    await pay(ama, shop, phone="0244120001")
    await later(db, 10)
    payment = (await db.exec(select(Payment))).one()
    assert payment.status == PaymentStatus.FAILED
    assert (await news(ama))["news"] == []


async def test_once_however_often_the_provider_repeats_it(ama, shop, db):
    id = uuid.UUID((await pay(ama, shop, 50_00)).json()["id"])
    paid = ChargeResult(ChargeStatus.PAID, amount=50_00)

    async def told():
        async with async_session() as session:
            await payments.apply_result(id, paid, session)

    await asyncio.gather(*(told() for _ in range(8)))
    await told()
    assert len((await news(ama))["news"]) == 1


async def test_many_payments_at_once(ama, shop, db):
    ids = [uuid.UUID((await pay(ama, shop, 50_00)).json()["id"]) for _ in range(6)]

    async def told(id):
        async with async_session() as session:
            await payments.apply_result(
                id, ChargeResult(ChargeStatus.PAID, amount=50_00), session
            )

    await asyncio.gather(*(told(id) for id in ids))
    assert (await news(ama))["new"] == 6


@pytest.mark.parametrize(
    "broken",
    ["backend.app.ledger.service.record", "backend.app.payments.service.record_news"],
)
async def test_saved_together_with_the_payment_or_not_at_all(
    ama, shop, db, monkeypatch, broken
):
    id = uuid.UUID((await pay(ama, shop, 50_00)).json()["id"])

    async def fail(*_, **__):
        raise RuntimeError("The database went away")

    paid = ChargeResult(ChargeStatus.PAID, amount=50_00)
    with monkeypatch.context() as patch:
        patch.setattr(broken, fail)
        with pytest.raises(RuntimeError):
            async with async_session() as session:
                await payments.apply_result(id, paid, session)
    payment = (await db.exec(select(Payment))).one()
    assert payment.status == PaymentStatus.PENDING
    assert (await news(ama))["news"] == []

    async with async_session() as session:
        await payments.apply_result(id, paid, session)
    assert len((await news(ama))["news"]) == 1


async def test_a_broken_queue_changes_nothing(ama, shop, db, queue, monkeypatch):
    def broken(**_):
        raise ConnectionError

    monkeypatch.setattr(send_notification_task, "apply_async", broken)
    await sale(ama, shop, db)
    assert (await news(ama))["new"] == 1


async def test_also_what_does_not_pop_up_on_devices(ama, shop, db):
    r = await ama.post(
        f"{shop}/notifications", json={"kind": Kind.PAYMENT_RECEIVED, "on": False}
    )
    assert r.status_code == 200, r.text
    await sale(ama, shop, db)
    assert (await news(ama))["new"] == 1


async def test_the_latest_ten_newest_first(ama, shop, db):
    await recorded(db, 12, shop)
    found = await news(ama)
    assert found["new"] == 12
    amounts = [f"GHS 1.{i:02} received" for i in range(11, 1, -1)]
    assert [item["title"] for item in found["news"]] == amounts


async def test_counting_stops_at_a_hundred(ama, shop, db):
    await recorded(db, 105, shop)
    assert (await news(ama))["new"] == 100


# What was seen


async def test_opening_it_clears_the_number_on_every_device(ama, shop, db, outbox):
    phone = await log_in(outbox, "ama@example.com")
    await sale(ama, shop, db)
    after = await see(ama, (await news(ama))["up_to"])
    assert after["new"] == 0
    assert [item["new"] for item in after["news"]] == [False]
    assert (await news(phone)) == after


async def test_not_for_a_colleague(ama, shop, db, outbox):
    kofi = await join(outbox, db, "kofi@example.com")
    await sale(ama, shop, db)
    await see(ama, (await news(ama))["up_to"])
    assert (await news(kofi))["new"] == 1


async def test_one_that_arrives_meanwhile_is_still_new(ama, shop, db):
    await sale(ama, shop, db, 50_00)
    shown = await news(ama)
    await sale(ama, shop, db, 70_00)
    after = await see(ama, shown["up_to"])
    assert after["new"] == 1
    assert [(i["title"], i["new"]) for i in after["news"]] == [
        ("GHS 70.00 received", True),
        ("GHS 50.00 received", False),
    ]


async def test_an_old_page_does_not_bring_the_number_back(ama, shop, db):
    await sale(ama, shop, db)
    old = await news(ama)
    await sale(ama, shop, db)
    await see(ama, (await news(ama))["up_to"])
    assert (await see(ama, old["up_to"]))["new"] == 0


async def test_nobody_has_seen_the_future(ama, shop, db):
    await see(ama, (utc_now() + timedelta(days=365)).isoformat())
    await sale(ama, shop, db)
    assert (await news(ama))["new"] == 1


@pytest.mark.parametrize("up_to", [None, "", "yesterday", "2026-12-30T10:00:00"])
async def test_a_moment_that_makes_no_sense(ama, up_to):
    r = await ama.post(f"{API}/seen", json={"up_to": up_to})
    assert r.status_code == 422


async def test_waits_a_moment_so_none_is_skipped(ama, shop, db, monkeypatch):
    """Two saved at the same time can finish in the other order. The later one must not
    make the earlier one seen"""
    monkeypatch.setattr(the_list, "SETTLES", timedelta(seconds=30))
    await sale(ama, shop, db)
    assert await news(ama) == {"new": 0, "up_to": None, "news": []}
    # Nor can it be marked as seen
    await see(ama, utc_now().isoformat())
    monkeypatch.setattr(the_list, "SETTLES", timedelta(0))
    assert (await news(ama))["new"] == 1


# Who sees it


@pytest.mark.parametrize(
    "role,count",
    [
        (MerchantRole.OWNER, 1),
        (MerchantRole.ADMIN, 1),
        (MerchantRole.CASHIER, 1),
        (MerchantRole.DEVELOPER, 0),
    ],
)
async def test_what_each_role_sees(ama, shop, db, role, count):
    await sale(ama, shop, db)
    await set_role(db, role)
    found = await news(ama)
    assert found["new"] == len(found["news"]) == count


async def test_only_from_when_they_joined(ama, shop, db, outbox):
    await sale(ama, shop, db, 50_00)
    kofi = await join(outbox, db, "kofi@example.com")
    assert (await news(kofi))["news"] == []
    await sale(ama, shop, db, 70_00)
    assert [i["title"] for i in (await news(kofi))["news"]] == ["GHS 70.00 received"]


async def test_nothing_after_they_left(ama, shop, db, outbox):
    kofi = await join(outbox, db, "kofi@example.com")
    await sale(ama, shop, db)
    assert (await news(kofi))["new"] == 1
    member = MerchantMember.role == MerchantRole.CASHIER
    await db.delete((await db.exec(select(MerchantMember).where(member))).one())
    await db.commit()
    assert await news(kofi) == {"new": 0, "up_to": None, "news": []}


async def test_nothing_of_another_shop(ama, shop, db, outbox):
    await activated(outbox, "esi@example.com")
    esi = await log_in(outbox, "esi@example.com")
    await sale(ama, shop, db)
    assert (await news(esi))["news"] == []


async def test_with_more_shops_each_line_has_its_name(ama, shop, db):
    other = new_merchant("Ama's Soap")
    db.add(other)
    await db.flush()
    user = (await db.exec(select(User))).one()
    db.add(
        MerchantMember(user_id=user.id, merchant_id=other.id, role=MerchantRole.CASHIER)
    )
    await db.commit()
    await sale(ama, shop, db, 50_00)
    await sale(ama, f"/api/v1/merchants/{other.id}", db, 70_00)
    first = (await db.exec(select(Merchant).where(Merchant.id != other.id))).one()
    found = await news(ama)
    assert found["new"] == 2
    assert [(i["title"], i["shop"]) for i in found["news"]] == [
        ("GHS 70.00 received", "Ama's Soap"),
        ("GHS 50.00 received", first.business_name),
    ]


async def test_signed_out_people_see_nothing(ama):
    assert (await client().get(API)).status_code == 401
    body = {"up_to": utc_now().isoformat()}
    assert (await client().post(f"{API}/seen", json=body)).status_code == 401
    await ama.post(f"{AUTH}/logout")
    assert (await ama.get(API)).status_code == 401


# Old ones


async def test_old_ones_are_removed(ama, shop, db):
    days = settings.KEEP_NEWS_DAYS
    assert days == 90
    now = utc_now()
    for age in (timedelta(days=days, minutes=1), timedelta(days=days, minutes=-1)):
        await recorded(db, 1, shop, created_at=now - age)
    await the_list.forget_old_news()
    db.expire_all()
    [left] = (await db.exec(select(NewsItem))).all()
    assert left.created_at > now - timedelta(days=days)
    assert forget_old_news_task.name == "forget_old_news"
