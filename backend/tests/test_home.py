import uuid
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlmodel import select, update

from backend.app.auth.models import utc_now
from backend.app.merchants.models import MerchantMember, MerchantRole
from backend.app.payments.models import Payment, PaymentStatus
from backend.app.payments.periods import Period, day_range, month_range, period_range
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
        (utc(2026, 12, 29, 23), "last_30_days", utc(2026, 11, 30), utc(2026, 12, 30)),
        (utc(2026, 12, 29), "last_90_days", utc(2026, 10, 1), utc(2026, 12, 30)),
        (utc(2026, 12, 29), "last_12_months", utc(2025, 12, 30), utc(2026, 12, 30)),
    ],
)
def test_where_periods_start_and_end(now, period, start, end):
    assert period_range(Period(period), now) == (start, end)


@pytest.mark.parametrize(
    "day,start,end",
    [
        (date(2026, 12, 31), utc(2026, 12, 1), utc(2027, 1, 1)),
        (date(2028, 2, 1), utc(2028, 2, 1), utc(2028, 3, 1)),
    ],
)
def test_where_a_month_starts_and_ends(day, start, end):
    assert month_range(day) == (start, end)


def test_where_a_day_starts_and_ends():
    assert day_range(date(2026, 12, 31)) == (utc(2026, 12, 31), utc(2027, 1, 1))


async def home(who, shop, period="today", **params) -> dict:
    r = await who.get(f"{shop}/home", params={"period": period, **params})
    assert r.status_code == 200, r.text
    return r.json()


async def test_a_new_shop(ama, shop):
    today = utc_now().date()
    assert await home(ama, shop) == {
        "pause": None,
        "business": {"kind": "individual", "papers": None},
        "period": "today",
        "day": None,
        "today": str(today),
        "month": str(today.replace(day=1)),
        "days": [],
        "total": 0,
        "count": 0,
        "payments": [],
        "newest_paid": None,
        "first_paid_on": None,
        "refunded": 0,
        "refund_count": 0,
        "failed_refunds": [],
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


async def pay_on(ama, shop, db, amount, moment) -> str:
    id = (await pay(ama, shop, amount)).json()["id"]
    await later(db, 10)
    await db.exec(
        update(Payment)
        .where(Payment.id == uuid.UUID(id))
        .values(created_at=moment - timedelta(minutes=1), completed_at=moment)
    )
    await db.commit()
    return id


async def test_the_days_of_the_month(ama, shop, db):
    """Around the turn of the month, and only what was paid"""
    midnight = utc_now().replace(hour=0, minute=0, second=0, microsecond=0)
    first = midnight.replace(day=1)
    just_before = first - timedelta(microseconds=1)
    await pay_on(ama, shop, db, 10_00, first)
    await pay_on(ama, shop, db, 5_00, first + timedelta(hours=23, minutes=59))
    await pay_on(ama, shop, db, 70_00, just_before)
    await pay(ama, shop, 90_00, phone="0244120001")
    await later(db, 10)

    this_month = await home(ama, shop)
    assert this_month["month"] == str(first.date())
    assert this_month["days"] == [{"day": str(first.date()), "total": 15_00}]

    # Longer periods add up more, but the calendar stays on this month
    longer = await home(ama, shop, "last_90_days")
    assert longer["total"] == 85_00
    assert (longer["month"], longer["days"]) == (
        this_month["month"],
        this_month["days"],
    )


async def test_looking_back_through_the_months(ama, shop, db):
    """The calendar moves, and what else is on the page stays"""
    midnight = utc_now().replace(hour=0, minute=0, second=0, microsecond=0)
    last_day = midnight.replace(day=1) - timedelta(days=1)
    first_day = last_day.replace(day=1)
    await pay_on(ama, shop, db, 10_00, midnight)
    await pay_on(ama, shop, db, 20_00, last_day + timedelta(hours=23))
    await pay_on(ama, shop, db, 30_00, first_day)
    older = first_day - timedelta(microseconds=1)
    await pay_on(ama, shop, db, 40_00, older)
    failed = (await pay(ama, shop, 5_00, phone="0244120001")).json()["id"]
    await later(db, 10)
    await db.exec(
        update(Payment)
        .where(Payment.id == uuid.UUID(failed))
        .values(completed_at=older - timedelta(days=90))
    )
    await db.commit()

    # Any day of the month will do
    body = await home(ama, shop, month=last_day.date())
    assert body["month"] == str(first_day.date())
    assert body["days"] == [
        {"day": str(first_day.date()), "total": 30_00},
        {"day": str(last_day.date()), "total": 20_00},
    ]
    assert (body["period"], body["total"], body["count"]) == ("today", 10_00, 1)
    # So the page knows where to stop. Failed ones don't count
    assert body["first_paid_on"] == str(older.date())

    body = await home(ama, shop, day=midnight.date(), month=older.date())
    assert (body["day"], body["total"]) == (str(midnight.date()), 10_00)
    assert body["days"] == [{"day": str(older.date()), "total": 40_00}]


async def test_one_day(ama, shop, db):
    first = utc_now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    id = await pay_on(ama, shop, db, 10_00, first)
    before = await pay_on(ama, shop, db, 70_00, first - timedelta(microseconds=1))

    body = await home(ama, shop, day=first.date())
    assert (body["period"], body["day"]) == (None, str(first.date()))
    assert (body["total"], body["count"]) == (10_00, 1)
    assert [p["id"] for p in body["payments"]] == [id]

    # The calendar shows the month of the chosen day
    day = (first - timedelta(days=1)).date()
    body = await home(ama, shop, day=day)
    assert [p["id"] for p in body["payments"]] == [before]
    assert body["month"] == str(day.replace(day=1))
    assert body["days"] == [{"day": str(day), "total": 70_00}]


@pytest.mark.parametrize("day", ["yesterday", "2026-02-30", "0001-01-01", "9999-12-31"])
async def test_a_day_that_makes_no_sense(ama, shop, day):
    for name in ("day", "month"):
        r = await ama.get(f"{shop}/home", params={name: day})
        assert r.status_code == 422


async def ids(who, shop, **params) -> list[str]:
    r = await who.get(f"{shop}/payments", params=params)
    assert r.status_code == 200, r.text
    return [p["id"] for p in r.json()["payments"]]


async def test_the_list_and_home_agree_on_a_period(ama, shop, db):
    midnight = utc_now().replace(hour=0, minute=0, second=0, microsecond=0)
    first = midnight - timedelta(days=29)
    # Asked for before the 30 days, but paid in them
    late = await pay_on(ama, shop, db, 10_00, first)
    before = await pay_on(ama, shop, db, 70_00, first - timedelta(microseconds=1))
    older = await pay_on(ama, shop, db, 20_00, midnight - timedelta(days=364))
    oldest = await pay_on(ama, shop, db, 30_00, midnight - timedelta(days=365))
    waiting = (await pay(ama, shop, 5_00)).json()["id"]

    last_30 = {waiting, late}
    for period, expected in {
        "last_30_days": last_30,
        "last_90_days": last_30 | {before},
        "last_12_months": last_30 | {before, older},
        None: last_30 | {before, older, oldest},
    }.items():
        params = {"period": period} if period else {}
        assert set(await ids(ama, shop, **params)) == expected
    for period in Period:
        shown = (await home(ama, shop, period.value))["payments"]
        assert set(await ids(ama, shop, period=period.value)) == {
            p["id"] for p in shown
        }


async def test_the_list_by_status(ama, shop, db):
    paid = (await pay(ama, shop, 1_00)).json()["id"]
    failed = (await pay(ama, shop, 2_00, phone="0244120001")).json()["id"]
    await later(db, 10)
    waiting = (await pay(ama, shop, 3_00)).json()["id"]
    assert await ids(ama, shop, status="paid") == [paid]
    assert await ids(ama, shop, status="failed") == [failed]
    assert await ids(ama, shop, status="pending") == [waiting]
    assert await ids(ama, shop, status="paid", period="last_30_days") == [paid]
    for wrong in ({"status": "lost"}, {"period": "last_month"}):
        r = await ama.get(f"{shop}/payments", params=wrong)
        assert r.status_code == 422


async def test_paging_while_payments_arrive_and_change(ama, shop, db):
    """The last one seen no longer fits the filter, and new ones came in"""
    made = [(await pay(ama, shop, 1_00 + i)).json()["id"] for i in range(5)]
    params = {"limit": 2, "status": "pending"}
    page = (await ama.get(f"{shop}/payments", params=params)).json()
    assert [p["id"] for p in page["payments"]] == [made[4], made[3]]

    await db.exec(
        update(Payment)
        .where(Payment.id == uuid.UUID(made[3]))
        .values(status=PaymentStatus.FAILED, completed_at=utc_now())
    )
    await db.commit()
    await pay(ama, shop, 9_00)
    assert await ids(ama, shop, **params, before=page["next"]) == [made[2], made[1]]
