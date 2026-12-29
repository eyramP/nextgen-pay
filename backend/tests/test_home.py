import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlmodel import select, update

from backend.app.auth.models import utc_now
from backend.app.merchants.models import MerchantMember, MerchantRole
from backend.app.payments.models import Payment
from backend.app.payments.periods import Period, period_range
from backend.tests.conftest import AUTH, activated, client, log_in
from backend.tests.test_payments import later, pay


def utc(*parts: int) -> datetime:
    return datetime(*parts, tzinfo=timezone.utc)


@pytest.mark.parametrize(
    "now,period,start,end",
    [
        (utc(2026, 3, 1, 0, 0), "today", utc(2026, 3, 1), utc(2026, 3, 2)),
        (utc(2026, 2, 28, 23, 59, 59), "today", utc(2026, 2, 28), utc(2026, 3, 1)),
        (utc(2026, 3, 3, 9), "last_7_days", utc(2026, 2, 25), utc(2026, 3, 4)),
        (utc(2026, 12, 31, 23), "this_month", utc(2026, 12, 1), utc(2027, 1, 1)),
        (utc(2027, 1, 1), "last_month", utc(2026, 12, 1), utc(2027, 1, 1)),
        (utc(2028, 3, 31), "last_month", utc(2028, 2, 1), utc(2028, 3, 1)),
    ],
)
def test_where_periods_start_and_end(now, period, start, end):
    assert period_range(Period(period), now) == (start, end)


async def home(who, shop, period="today") -> dict:
    r = await who.get(f"{shop}/home", params={"period": period})
    assert r.status_code == 200, r.text
    return r.json()


async def test_a_new_shop(ama, shop):
    assert await home(ama, shop) == {
        "period": "today",
        "total": 0,
        "count": 0,
        "payments": [],
        "newest_paid": None,
    }


async def test_only_paid_payments_are_counted(ama, shop, db):
    paid = (await pay(ama, shop, 50_00)).json()["id"]
    failed = (await pay(ama, shop, 70_00, phone="0244120001")).json()["id"]
    await later(db, 10)
    waiting = (await pay(ama, shop, 90_00, phone="0244123456")).json()["id"]

    body = await home(ama, shop)
    assert (body["total"], body["count"]) == (50_00, 1)
    assert {p["id"]: p["status"] for p in body["payments"]} == {
        paid: "paid",
        failed: "failed",
        waiting: "pending",
    }
    assert body["newest_paid"]["id"] == paid


async def test_a_payment_belongs_to_the_day_it_was_paid(ama, shop, db):
    """Asked for just before midnight, paid just after"""
    id = (await pay(ama, shop, 50_00)).json()["id"]
    await later(db, 10)
    midnight = utc_now().replace(hour=0, minute=0, second=0, microsecond=0)

    async def paid_at(moment):
        await db.exec(
            update(Payment).values(
                created_at=midnight - timedelta(minutes=1), completed_at=moment
            )
        )
        await db.commit()
        return await home(ama, shop)

    today = await paid_at(midnight)
    assert (today["total"], [p["id"] for p in today["payments"]]) == (50_00, [id])
    yesterday = await paid_at(midnight - timedelta(microseconds=1))
    assert (yesterday["total"], yesterday["payments"]) == (0, [])
    # Still known as the newest one, so the page knows the shop has been paid before
    assert yesterday["newest_paid"]["id"] == id
    assert (await home(ama, shop, "last_7_days"))["total"] == 50_00


async def test_the_latest_come_first_by_when_they_finished(ama, shop, db):
    slow = (await pay(ama, shop, phone="0244120004")).json()["id"]
    others = [(await pay(ama, shop, 1_00)).json()["id"] for _ in range(11)]
    await later(db, 10)
    assert slow not in [p["id"] for p in (await home(ama, shop))["payments"]]
    # Asked for first, paid last: it must not stay hidden below the others
    await later(db, 60)
    body = await home(ama, shop)
    assert body["payments"][0]["id"] == slow == body["newest_paid"]["id"]
    assert len(body["payments"]) == 10
    assert body["count"] == len(others) + 1


async def test_the_shop_never_sees_a_whole_phone_number(ama, shop):
    made = await pay(ama, shop, phone="024 412 3456")
    replies = [
        made,
        await ama.get(f"{shop}/home"),
        await ama.get(f"{shop}/payments"),
        await ama.get(f"{shop}/payments/{made.json()['id']}"),
    ]
    for r in replies:
        assert "024 ••• 3456" in r.text
        assert "244123456" not in r.text and "4123456" not in r.text


async def test_who_may_see_the_home_page(ama, outbox, shop, db):
    await pay(ama, shop)
    await activated(outbox, "kofi@example.com")
    kofi = await log_in(outbox, "kofi@example.com", ip="10.0.0.2")
    assert (await kofi.get(f"{shop}/home")).status_code == 404
    assert (await client().get(f"{shop}/home")).status_code == 401
    mine = (await kofi.get(f"{AUTH}/me")).json()["merchants"][0]["merchant_id"]
    assert (await home(kofi, f"/api/v1/merchants/{mine}"))["payments"] == []

    member = (
        await db.exec(
            select(MerchantMember).where(
                MerchantMember.merchant_id == uuid.UUID(shop.split("/")[-1])
            )
        )
    ).one()
    for role in MerchantRole:
        member.role = role
        await db.commit()
        body = await home(ama, shop)
        assert len(body["payments"]) == 1 and "balance" not in body


async def test_an_unknown_period(ama, shop):
    r = await ama.get(f"{shop}/home", params={"period": "forever"})
    assert r.status_code == 422
