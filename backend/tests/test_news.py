"""The list behind the bell. It works without Firebase, so most tests have none"""

import asyncio
import uuid
from datetime import timedelta

import pytest
from sqlmodel import delete, select, update

from backend.app.auth.models import User, utc_now
from backend.app.core.config import settings
from backend.app.core.db import async_session
from backend.app.ledger import service as ledger
from backend.app.merchants.models import Merchant, MerchantMember, MerchantRole
from backend.app.merchants.service import new_merchant
from backend.app.notifications import news as the_list
from backend.app.notifications import service
from backend.app.notifications.models import Kind, NewsItem
from backend.app.notifications.tasks import forget_old_news_task, send_notification_task
from backend.app.payments import refunds
from backend.app.payments import service as payments
from backend.app.payments.models import (
    Payment,
    PaymentStatus,
    Refund,
    RefundFailure,
    RefundStatus,
)
from backend.app.payments.providers import (
    ChargeResult,
    ChargeStatus,
    RefundResult,
    RefundState,
)
from backend.app.payouts import payday
from backend.app.payouts.models import Payout, PayoutFailure, PayoutStatus
from backend.app.payouts.providers import PayoutResult, PayoutState
from backend.tests.conftest import AUTH, activated, client, log_in
from backend.tests.test_change_account import OTHER
from backend.tests.test_notifications import HEARS, sale
from backend.tests.test_payments import later, pay
from backend.tests.test_payout_account import (
    add,
    confirm,
    look_up,
    send_code,
    set_role,
)
from backend.tests.test_payouts import sell
from backend.tests.test_refunds import refund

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
    assert await news(ama) == {"new": 0, "up_to": None, "news": [], "arrived": []}
    id = await sale(ama, shop, db)
    found = await news(ama)
    assert found["new"] == 1
    [item] = found["news"]
    assert item["title"] == "GHS 50.00 received"
    assert item["simulated"] is True
    assert item["path"] == f"/dashboard/payments?payment={id}"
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


# Payouts, refunds and the payout account

PROBLEMS = [
    service.Event.PAYOUT_FAILED,
    service.Event.PAYOUT_WAITING,
    service.Event.PAYOUT_REFUSED,
    service.Event.REFUND_FAILED,
    service.Event.ACCOUNT_CHANGED,
    service.Event.BUSINESS_REFUSED,
]


async def told(who) -> list[tuple[str, str]]:
    return [(item["title"], item["path"]) for item in (await news(who))["news"]]


@pytest.fixture
async def ready(ama, shop, outbox, db) -> str:
    """A shop with an account and a sale. Its own notification is out of the way"""
    await add(ama, shop, outbox)
    id = await sell(ama, shop, db, when=utc_now())
    await db.exec(delete(NewsItem))
    await db.commit()
    return id


async def test_a_payout_that_arrives(ama, ready):
    [payout] = await payday.pay_now()
    assert await told(ama) == []  # only on its way
    paid = PayoutResult(PayoutState.PAID, amount=payout.amount)
    await asyncio.gather(*(payday.apply_result(payout.id, paid) for _ in range(5)))
    assert await told(ama) == [("Payout of GHS 98.05 sent", "/dashboard/payouts")]


async def test_a_payout_that_fails_and_then_waits(ama, ready, monkeypatch):
    [payout] = await payday.pay_now()
    failed = PayoutResult(PayoutState.FAILED, reason=PayoutFailure.PROVIDER)
    for _ in range(2):
        await payday.apply_result(payout.id, failed)
    assert await told(ama) == [
        ("Your payout of GHS 98.05 failed", "/dashboard/payouts")
    ]
    monkeypatch.setattr(settings, "CHECK_PAYOUTS_ABOVE", 50_00)
    await payday.pay_now()
    assert (await told(ama))[0] == (
        "Your payout of GHS 98.05 waits for a check",
        "/dashboard/payouts",
    )


async def test_a_refund_that_fails(ama, shop, ready):
    made = (await refund(ama, shop, ready, 10_00)).json()["id"]
    assert await told(ama) == []
    failed = RefundResult(RefundState.FAILED, reason=RefundFailure.ACCOUNT)
    for _ in range(2):
        await refunds.apply_result(uuid.UUID(made), failed)
    assert await told(ama) == [
        ("A refund of GHS 10.00 failed", f"/dashboard/payments?payment={ready}")
    ]


async def test_a_refund_that_works_is_not_news(ama, shop, ready):
    made = (await refund(ama, shop, ready, 10_00)).json()["id"]
    done = RefundResult(RefundState.REFUNDED, amount=10_00)
    await refunds.apply_result(uuid.UUID(made), done)
    assert await told(ama) == []


async def test_a_changed_account(ama, shop, outbox):
    await add(ama, shop, outbox)
    assert await told(ama) == []  # the first one changes nothing
    changed = await add(ama, shop, outbox, OTHER)
    assert await told(ama) == [
        ("Your payout account was changed", "/dashboard/payouts")
    ]
    r = await confirm(ama, shop, changed["id"], "000000")  # the first reply was lost
    assert r.status_code == 200
    assert len(await told(ama)) == 1


@pytest.mark.parametrize("what", ["waits", "ends", "refund", "account"])
async def test_the_change_is_not_saved_without_its_news(
    ama, shop, outbox, ready, db, monkeypatch, what
):
    async def fail(*_, **__):
        raise RuntimeError("The database went away")

    where = {
        "waits": "backend.app.payouts.payday",
        "ends": "backend.app.payouts.payday",
        "refund": "backend.app.payments.refunds",
        "account": "backend.app.payouts.service",
    }[what]
    monkeypatch.setattr(f"{where}.record_news", fail)
    if what == "waits":
        monkeypatch.setattr(settings, "CHECK_PAYOUTS_ABOVE", 50_00)
        assert await payday.pay_now() == []
        assert (await db.exec(select(Payout))).all() == []
    elif what == "ends":
        [payout] = await payday.pay_now()
        with pytest.raises(RuntimeError):
            await payday.apply_result(
                payout.id, PayoutResult(PayoutState.PAID, amount=payout.amount)
            )
        [saved] = (await db.exec(select(Payout))).all()
        assert saved.status == PayoutStatus.SENDING
    elif what == "refund":
        made = uuid.UUID((await refund(ama, shop, ready, 10_00)).json()["id"])
        with pytest.raises(RuntimeError):
            await refunds.apply_result(
                made, RefundResult(RefundState.FAILED, reason=RefundFailure.ACCOUNT)
            )
        [saved] = (await db.exec(select(Refund))).all()
        assert saved.status == RefundStatus.SENDING
    else:
        before = (await ama.get(f"{shop}/payout-account")).json()
        id = (await look_up(ama, shop, OTHER)).json()["id"]
        await send_code(ama, shop, id)
        r = await confirm(ama, shop, id, outbox[-1].code)
        assert r.status_code == 500
        assert (await ama.get(f"{shop}/payout-account")).json() == before
    assert sum((await ledger.totals(db)).values()) == 0


@pytest.mark.parametrize("role", MerchantRole)
async def test_each_role_sees_the_kinds_it_can_get_on_its_devices(ama, shop, db, role):
    team = [e for e in service.Event if e not in service.CUSTOMER_EVENTS]
    for event in team:
        await recorded(db, 1, shop, event=event.value)
    await set_role(db, role)
    # The whole list, because the bell shows only ten
    everything = (await ama.get("/api/v1/notifications/all")).json()["news"]
    titles = {item["title"] for item in everything}
    assert titles == {
        service.NEWS[event].title.format(amount="GHS 1.00")
        for event in team
        if service.NEWS[event].kind.value in HEARS[role]
    }


@pytest.mark.parametrize("event", PROBLEMS)
async def test_a_problem_comes_first_until_it_was_seen(ama, shop, db, event):
    """Also when it is older than the ten that fit"""
    old = utc_now() - timedelta(hours=5)
    await recorded(db, 1, shop, event=event.value, created_at=old)
    await recorded(db, 12, shop)
    problem = service.NEWS[event].title.format(amount="GHS 1.00")
    found = await news(ama)
    titles = [item["title"] for item in found["news"]]
    assert found["new"] == 13
    assert titles == [problem] + [f"GHS 1.{i:02} received" for i in range(11, 2, -1)]

    # Everything up to the newest was seen, not up to the first line
    assert found["up_to"] == found["news"][1]["created_at"]
    after = await see(ama, found["up_to"])
    assert after["new"] == 0
    assert problem not in [item["title"] for item in after["news"]]
    assert len(after["news"]) == 10


async def test_a_seen_problem_is_in_its_place_in_time(ama, shop, db):
    await recorded(db, 1, shop, event=service.Event.PAYOUT_FAILED.value)
    await see(ama, (await news(ama))["up_to"])
    await recorded(db, 1, shop, created_at=utc_now())
    titles = [item["title"] for item in (await news(ama))["news"]]
    assert titles == ["GHS 1.00 received", "Your payout of GHS 1.00 failed"]


async def test_more_problems_than_fit(ama, shop, db):
    await recorded(db, 12, shop, event=service.Event.PAYOUT_FAILED.value)
    await recorded(db, 1, shop, created_at=utc_now())
    found = await news(ama)
    assert found["new"] == 13 and len(found["news"]) == 10
    assert all("failed" in item["title"] for item in found["news"])
    assert (await see(ama, found["up_to"]))["new"] == 0


async def test_one_from_before_payments_could_be_opened(ama, shop, db):
    await recorded(db, 1, shop)
    assert (await told(ama))[0][1] == "/dashboard/payments"


# What arrives while a page is open


async def arrived(who, after) -> list[dict]:
    r = await who.get(API, params={"after": after})
    assert r.status_code == 200, r.text
    return r.json()["arrived"]


async def test_only_what_came_after_the_last_check(ama, shop, db):
    await recorded(db, 3, shop)
    before = await news(ama)
    assert before["arrived"] == []
    assert await arrived(ama, before["up_to"]) == []
    await sale(ama, shop, db)
    [line] = await arrived(ama, before["up_to"])
    assert line["title"] == "GHS 50.00 received"
    assert (line["kind"], line["problem"]) == ("payment_received", False)
    assert await arrived(ama, (await news(ama))["up_to"]) == []


async def test_the_first_one_ever(ama, shop, db):
    assert (await news(ama))["up_to"] is None
    await sale(ama, shop, db)
    assert len(await arrived(ama, "1970-01-01T00:00:00Z")) == 1


async def test_a_payment_arrives_behind_ten_problems(ama, shop, db):
    problem = service.Event.REFUND_FAILED.value
    await recorded(db, 10, shop, event=problem)
    before = await news(ama)
    await sale(ama, shop, db)
    found = (await ama.get(API, params={"after": before["up_to"]})).json()
    assert all("failed" in line["title"] for line in found["news"])
    assert [line["title"] for line in found["arrived"]] == ["GHS 50.00 received"]


async def test_seeing_them_elsewhere_changes_nothing(ama, shop, db):
    await recorded(db, 1, shop)
    before = await news(ama)
    await sale(ama, shop, db)
    await see(ama, (await news(ama))["up_to"])
    assert len(await arrived(ama, before["up_to"])) == 1


@pytest.mark.parametrize("event", service.Event)
async def test_which_ones_are_problems(ama, shop, db, event):
    if event in service.CUSTOMER_EVENTS:
        return
    await recorded(db, 1, shop, event=event.value)
    [line] = (await news(ama))["news"]
    assert line["problem"] == (event in service.PROBLEMS)
    assert line["kind"] == service.NEWS[event].kind.value


async def test_a_role_hears_only_its_own(ama, shop, db):
    for event in (service.Event.PAYMENT_RECEIVED, service.Event.PAYOUT_FAILED):
        await recorded(db, 1, shop, event=event.value)
    await set_role(db, MerchantRole.CASHIER)
    [line] = await arrived(ama, "1970-01-01T00:00:00Z")
    assert line["kind"] == "payment_received"


async def test_after_nonsense(ama):
    assert (await ama.get(API, params={"after": "yesterday"})).status_code == 422


# The full list


async def pages(who) -> list[list[dict]]:
    """Every page, by asking for more after the last line each time"""
    found, after = [], {}
    while True:
        r = await who.get(f"{API}/all", params=after)
        assert r.status_code == 200, r.text
        found.append(r.json()["news"])
        if not r.json()["more"]:
            return found
        last = found[-1][-1]
        after = {"before": last["created_at"], "before_id": last["id"]}


async def test_everything_in_pages_newest_first(ama, shop, db):
    await recorded(db, 60, shop)
    found = await pages(ama)
    assert [len(page) for page in found] == [25, 25, 10]
    lines = [line for page in found for line in page]
    assert lines == sorted(lines, key=lambda line: line["created_at"], reverse=True)
    assert len({line["id"] for line in lines}) == 60


async def test_exactly_one_page(ama, shop, db):
    await recorded(db, 25, shop)
    assert [len(page) for page in await pages(ama)] == [25]


async def test_nothing_yet(ama, shop):
    assert await pages(ama) == [[]]


async def test_none_missed_or_twice_while_new_ones_arrive(ama, shop, db):
    await recorded(db, 30, shop)
    first = (await ama.get(f"{API}/all")).json()["news"]
    await sale(ama, shop, db)
    last = first[-1]
    after = {"before": last["created_at"], "before_id": last["id"]}
    rest = (await ama.get(f"{API}/all", params=after)).json()["news"]
    assert len({line["id"] for line in first + rest}) == 30


async def test_many_at_the_same_moment(ama, shop, db):
    await recorded(db, 60, shop, created_at=utc_now() - timedelta(minutes=1))
    lines = [line["id"] for page in await pages(ama) for line in page]
    assert len(lines) == len(set(lines)) == 60


async def test_problems_are_in_their_place_in_time(ama, shop, db):
    problem = service.Event.REFUND_FAILED.value
    await recorded(
        db, 1, shop, event=problem, created_at=utc_now() - timedelta(hours=1)
    )
    await recorded(db, 3, shop)
    [lines] = await pages(ama)
    assert ["failed" in line["title"] for line in lines] == [False] * 3 + [True]
    assert "failed" in (await news(ama))["news"][0]["title"]


async def test_looking_through_the_list_does_not_clear_the_number(ama, shop, db):
    await recorded(db, 3, shop)
    [lines] = await pages(ama)
    assert all(line["new"] for line in lines)
    latest = await news(ama)
    assert latest["new"] == 3
    await see(ama, latest["up_to"])
    [lines] = await pages(ama)
    assert not any(line["new"] for line in lines)


@pytest.mark.parametrize(
    "role, count", [(MerchantRole.CASHIER, 1), (MerchantRole.DEVELOPER, 0)]
)
async def test_the_full_list_depends_on_the_role(ama, shop, db, role, count):
    for event in (service.Event.PAYMENT_RECEIVED, service.Event.PAYOUT_FAILED):
        await recorded(db, 1, shop, event=event.value)
    await set_role(db, role)
    [lines] = await pages(ama)
    assert len(lines) == count


async def test_the_full_list_has_nothing_of_another_shop(ama, shop, db, outbox):
    await recorded(db, 1, shop)
    await activated(outbox, "kofi@example.com")
    kofi = await log_in(outbox, "kofi@example.com")
    assert await pages(kofi) == [[]]
    assert (await client().get(f"{API}/all")).status_code == 401


@pytest.mark.parametrize(
    "after", [{"before": "yesterday"}, {"before_id": "1"}, {"before": "2026-01-01"}]
)
async def test_a_page_after_nonsense(ama, after):
    assert (await ama.get(f"{API}/all", params=after)).status_code == 422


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
    assert await news(ama) == {"new": 0, "up_to": None, "news": [], "arrived": []}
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
    assert await news(kofi) == {"new": 0, "up_to": None, "news": [], "arrived": []}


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
