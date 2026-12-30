"""Staff pause a shop at once. Letting it continue takes a second person"""

import asyncio
import uuid
from datetime import timedelta

import pytest
from sqlmodel import col, select, update

from backend.app.auth.models import StaffRole, User, utc_now
from backend.app.core.db import async_session
from backend.app.main import app
from backend.app.merchants.models import MerchantMember, MerchantRole, Paused
from backend.app.merchants.service import lock_merchant
from backend.app.payments.models import Payment
from backend.app.payouts import payday
from backend.app.payouts.models import PayoutFailure
from backend.app.payouts.providers import PayoutResult, PayoutState
from backend.app.scripts.add_staff import add_staff
from backend.app.staff import changes
from backend.app.staff.models import Activity
from backend.tests.conftest import client, hired, set_up
from backend.tests.test_payments import balance, later, pay
from backend.tests.test_payout_account import add
from backend.tests.test_payouts import (
    MONDAY,
    SEVEN,
    after,
    arrive,
    at,
    pay_if_due,
    payouts,
    sell,
    share,
)
from backend.tests.test_refunds import refund

STAFF = "/api/v1/staff"
REASON = "The address on the papers doesn't exist"


async def someone(outbox, name: str, role: StaffRole, ip: str):
    await hired(outbox, f"{name}@example.com", role)
    return (await set_up(outbox, f"{name}@example.com", ip))[:2]


@pytest.fixture
async def kojo(outbox):
    """His browser and phone. He works in compliance"""
    return await someone(outbox, "kojo", StaffRole.COMPLIANCE, "10.0.0.8")


@pytest.fixture
async def efua(outbox):
    return await someone(outbox, "efua", StaffRole.ADMIN, "10.0.0.9")


def staff_shop(shop: str) -> str:
    return f"{STAFF}/shops/{shop.split('/')[-1]}"


async def pause(who, shop, level="payouts", reason=REASON, about_fraud=False):
    return await who[0].post(
        f"{staff_shop(shop)}/pause",
        json={"level": level, "reason": reason, "about_fraud": about_fraud},
    )


async def ask(who, shop, reason="They sent a new address", code=None):
    return await who[0].post(
        f"{staff_shop(shop)}/continue", json={"reason": reason, "code": code}
    )


async def to_do(who) -> dict:
    r = await who[0].get(f"{STAFF}/to-do")
    assert r.status_code == 200, r.text
    return r.json()


async def approve(who, change: str, code: str | None = None):
    return await who[0].post(
        f"{STAFF}/changes/{change}/approve", json={"code": code or who[1].code(30)}
    )


async def refuse(who, change: str, reason="Not yet"):
    return await who[0].post(
        f"{STAFF}/changes/{change}/refuse", json={"reason": reason}
    )


async def take_back(who, change: str):
    return await who[0].post(f"{STAFF}/changes/{change}/take-back")


async def home(who, shop) -> dict:
    return (await who.get(f"{shop}/home")).json()


async def log(db) -> list[str]:
    lines = await db.exec(
        select(Activity)
        .where(col(Activity.merchant_id).is_not(None))
        .order_by(col(Activity.id))
        .execution_options(populate_existing=True)
    )
    return [line.event for line in lines if line.event != "shop_opened"]


@pytest.fixture
async def asked(kojo, shop, outbox) -> str:
    """A paused shop, and the id of the request to let it continue"""
    assert (await pause(kojo, shop, "all")).status_code == 200
    r = await ask(kojo, shop)
    assert r.status_code == 201, r.text
    outbox.clear()
    return r.json()["request"]["id"]


# What a pause stops


async def test_payouts_are_paused_and_the_money_waits(
    kojo, efua, ama, shop, outbox, db
):
    await add(ama, shop, outbox)
    await sell(ama, shop, db, 100_00)
    r = await pause(kojo, shop)
    assert r.status_code == 200, r.text
    assert r.json()["pause"]["level"] == "payouts"

    assert await pay_if_due(SEVEN) == 0
    assert await payouts(ama, shop) == []
    assert await balance(ama, shop) == share(100_00)
    # Customers can still pay
    assert (await pay(ama, shop)).status_code == 201

    change = (await ask(kojo, shop)).json()["request"]["id"]
    assert (await approve(efua, change)).status_code == 200
    tuesday = at(after(MONDAY, 1), 7)
    assert await pay_if_due(tuesday) == 1
    [payout] = await payouts(ama, shop)
    assert payout["amount"] == share(100_00)


async def test_what_was_started_goes_on(kojo, ama, shop, outbox, db):
    await add(ama, shop, outbox)
    await sell(ama, shop, db, 100_00)
    assert await pay_if_due(SEVEN) == 1
    waiting = (await pay(ama, shop)).json()["id"]
    assert (await pause(kojo, shop, "all")).status_code == 200

    assert await arrive(db) == 1
    assert (await payouts(ama, shop))[0]["status"] == "paid"
    await later(db, 10)
    assert (await ama.get(f"{shop}/payments/{waiting}")).json()["status"] == "paid"


async def test_nobody_can_start_a_payment(kojo, ama, shop, db):
    code = (await ama.get("/api/v1/auth/me")).json()["merchants"][0]["code"]
    link = (await ama.post(f"{shop}/requests", json={"amount": 50_00})).json()["code"]
    first = await pay(ama, shop, key="the-same-key")
    customer = client("10.0.0.77")
    assert (await customer.get(f"/api/v1/shops/{code}")).json()["takes_payments"]

    assert (await pause(kojo, shop, "all")).status_code == 200
    shown = (await customer.get(f"/api/v1/shops/{code}")).json()
    assert shown == {
        "code": code,
        "business_name": "Ama's Shop",
        "takes_payments": False,
    }
    shown = (await customer.get(f"/api/v1/requests/{link}")).json()
    assert shown["shop"]["takes_payments"] is False

    order = {"channel": "mtn", "customer_phone": "024 412 0000"}
    for path, body in (
        (f"/api/v1/shops/{code}/payments", {**order, "amount": 10_00}),
        (f"/api/v1/requests/{link}/payments", order),
    ):
        r = await customer.post(
            path, json=body, headers={"Idempotency-Key": uuid.uuid4().hex}
        )
        assert r.status_code == 409
        assert "can't take payments right now" in r.json()["detail"]["message"]
        assert REASON not in r.text
    # Nor the shop itself
    for r in (
        await pay(ama, shop),
        await ama.post(f"{shop}/requests", json={"amount": 5_00}),
    ):
        assert r.status_code == 409
        assert "can't take payments right now" in r.json()["detail"]["message"]
    # A lost reply to one that was started is still found
    again = await pay(ama, shop, key="the-same-key")
    assert again.status_code == 201 and again.json()["id"] == first.json()["id"]
    assert len((await db.exec(select(Payment.id))).all()) == 1


async def test_the_owner_can_still_refund(kojo, ama, shop, db):
    sold = await sell(ama, shop, db, 100_00, when=utc_now())
    await pause(kojo, shop, "all")
    assert (await refund(ama, shop, sold, 10_00)).status_code == 201


async def _behind_the_lock(shop, change, act):
    """Whether act waits for a change of the shop that isn't saved yet"""
    async with async_session() as session:
        merchant = await lock_merchant(uuid.UUID(shop.split("/")[-1]), session)
        change(merchant)
        task = asyncio.create_task(act())
        await asyncio.sleep(0.4)
        assert not task.done()
        await session.commit()
    return await task


async def test_a_pause_cannot_cross_with_a_payment_or_a_payout(
    ama, shop, outbox, db, kojo
):
    await add(ama, shop, outbox)
    await sell(ama, shop, db, 100_00)

    def stop(merchant):
        merchant.paused = Paused.ALL
        merchant.paused_at = utc_now()
        merchant.pause_reason = REASON

    r = await _behind_the_lock(shop, stop, lambda: pay(ama, shop))
    assert r.status_code == 409

    def go_on(merchant):
        merchant.paused = Paused.NOTHING

    await _behind_the_lock(shop, go_on, lambda: pause(kojo, shop))
    assert await _behind_the_lock(shop, stop, lambda: pay_if_due(SEVEN)) == 0
    assert await balance(ama, shop) == share(100_00)


@pytest.mark.parametrize(
    "why, text",
    [
        (PayoutFailure.PROVIDER, "while your payouts are paused"),
        # The owner still has to solve this one
        (PayoutFailure.ACCOUNT, "account"),
    ],
)
async def test_a_payout_that_fails_while_paused(kojo, ama, shop, outbox, db, why, text):
    await add(ama, shop, outbox)
    await sell(ama, shop, db, 100_00)
    await pay_if_due(SEVEN)
    await pause(kojo, shop)
    outbox.clear()
    [payout] = await payouts(ama, shop)
    failed = PayoutResult(PayoutState.FAILED, reason=why)
    await payday.apply_result(uuid.UUID(payout["id"]), failed)
    assert await balance(ama, shop) == share(100_00)
    assert text in " ".join(outbox[0].body.split())
    assert ("are paused" in outbox[0].body) == (why == PayoutFailure.PROVIDER)
    assert await pay_if_due(at(after(MONDAY, 1), 7)) == 0


# Pausing


async def test_pausing_further_but_not_back(kojo, efua, shop):
    assert (await pause(kojo, shop, "payouts")).status_code == 200
    r = await pause(efua, shop, "all", "Worse than we thought", True)
    assert r.json()["pause"] == {
        "level": "all",
        "reason": "Worse than we thought",
        "about_fraud": True,
        "by_check": False,
        "at": r.json()["pause"]["at"],
    }
    for level in ("payouts", "all"):
        assert (await pause(kojo, shop, level)).status_code == 409


@pytest.mark.parametrize(
    "wrong",
    [
        {"level": "none"},
        {"level": "more"},
        {"reason": "  "},
        {"reason": "ab"},
        {"reason": "x" * 501},
        {"reason": "a\x00bcd"},
        {"about_fraud": None},
    ],
)
async def test_what_a_pause_needs(kojo, shop, wrong, db):
    body = {"level": "payouts", "reason": REASON, "about_fraud": False} | wrong
    r = await kojo[0].post(f"{staff_shop(shop)}/pause", json=body)
    assert r.status_code == 422
    del body["about_fraud"]
    assert (
        await kojo[0].post(f"{staff_shop(shop)}/pause", json=body)
    ).status_code == 422
    assert await log(db) == []


# What the shop hears


async def test_the_owner_hears_why(kojo, efua, ama, shop, outbox, pushed):
    outbox.clear()
    assert (await home(ama, shop))["pause"] is None
    await pause(kojo, shop, "payouts")
    [email] = outbox
    assert email.to == "ama@example.com" and "paused" in email.subject
    assert REASON in email.body and "help@example.com" in email.body
    assert "Ama's Shop" in email.body
    shown = (await home(ama, shop))["pause"]
    assert shown == {
        "level": "payouts",
        "reason": REASON,
        "support_email": "help@example.com",
        "at": shown["at"],
    }
    [line] = (await ama.get("/api/v1/notifications")).json()["news"]
    assert line["problem"] and "paused" in line["title"]
    assert REASON not in str(line)
    assert (await ama.get(f"{shop}/payouts/next")).json()["paused"] is True

    outbox.clear()
    change = (await ask(kojo, shop, "All is fine now")).json()["request"]["id"]
    assert outbox == []  # nothing has changed for the shop yet
    await approve(efua, change)
    [email] = outbox
    assert "continue" in email.subject and "All is fine now" not in email.body
    assert (await home(ama, shop))["pause"] is None
    assert (await ama.get(f"{shop}/payouts/next")).json()["paused"] is False
    newest = (await ama.get("/api/v1/notifications/all")).json()["news"][0]
    assert not newest["problem"] and "All is fine" not in str(newest)


async def test_about_fraud_the_shop_never_hears_why(kojo, ama, shop, outbox, db, efua):
    sold = await sell(ama, shop, db)
    outbox.clear()
    await pause(kojo, shop, "all", "Zebra scheme", about_fraud=True)
    await ask(kojo, shop, "Zebra scheme was a mistake")
    assert outbox and all(
        "Zebra" not in e.body and "fraud" not in e.body.lower() for e in outbox
    )
    asked = 0
    ids = {"{merchant_id}": shop.split("/")[-1], "{payment_id}": sold}
    code = (await ama.get("/api/v1/auth/me")).json()["merchants"][0]["code"]
    paths = [f"/api/v1/shops/{code}"]
    for path, methods in app.openapi()["paths"].items():
        for name, value in ids.items():
            path = path.replace(name, value)
        if "get" in methods and "/staff/" not in path and "{" not in path:
            paths.append(path)
    for path in paths:
        r = await ama.get(path)
        assert "Zebra" not in r.text and "fraud" not in r.text.lower(), path
        asked += r.status_code == 200
    assert asked >= 9
    shown = (await home(ama, shop))["pause"]
    assert shown["level"] == "all" and shown["reason"] is None
    r = await pay(ama, shop)
    assert "Zebra" not in r.text and "fraud" not in r.text.lower()


@pytest.mark.parametrize(
    "role", [MerchantRole.ADMIN, MerchantRole.CASHIER, MerchantRole.DEVELOPER]
)
async def test_the_team_hears_that_it_is_paused_but_only_the_owner_why(
    kojo, ama, shop, db, role
):
    await pause(kojo, shop, "all")
    await db.exec(update(MerchantMember).values(role=role))
    await db.commit()
    shown = (await home(ama, shop))["pause"]
    assert shown["level"] == "all" and shown["reason"] is None


async def test_a_cashier_hears_nothing_about_payouts(kojo, ama, shop, db):
    await pause(kojo, shop, "payouts")
    await db.exec(update(MerchantMember).values(role=MerchantRole.CASHIER))
    await db.commit()
    assert (await home(ama, shop))["pause"] is None


async def test_the_owner_cannot_switch_it_off(ama, shop):
    kinds = (await ama.get(f"{shop}/notifications")).json()["kinds"]
    [kind] = [k for k in kinds if k["kind"] == "shop_paused"]
    assert kind["always_on"]


async def test_an_email_that_cannot_be_sent_changes_nothing(
    kojo, ama, shop, monkeypatch
):
    from backend.app.core.emails import messages

    def broken(**_):
        raise RuntimeError("No queue")

    monkeypatch.setattr(messages.send_email_task, "delay", broken)
    assert (await pause(kojo, shop)).status_code == 200
    assert (await home(ama, shop))["pause"]["level"] == "payouts"


# The second person


async def test_letting_it_continue(kojo, efua, ama, shop, db, asked):
    waiting = (await to_do(efua))["waiting"]
    assert [w["id"] for w in waiting] == [asked]
    [change] = waiting
    assert change["kind"] == "continue" and change["by"] == "Efua Owusu"
    assert change["shop"]["business_name"] == "Ama's Shop"
    assert change["reason"] == "They sent a new address"
    assert change["old"]["level"] == "all" and change["old"]["reason"] == REASON
    assert change["status"] == "waiting"
    # He sees it as his own, not as something to answer
    mine = await to_do(kojo)
    assert mine["waiting"] == [] and [m["id"] for m in mine["mine"]] == [asked]
    opened = (await efua[0].get(staff_shop(shop))).json()
    assert opened["request"]["id"] == asked and opened["pause"]["level"] == "all"

    r = await approve(efua, asked)
    assert r.status_code == 200, r.text
    assert (await pay(ama, shop)).status_code == 201
    assert (await to_do(efua))["waiting"] == []
    [done] = (await to_do(kojo))["mine"]
    assert done["status"] == "approved" and done["answered_by"] == "Efua Owusu"
    opened = (await efua[0].get(staff_shop(shop))).json()
    assert opened["request"] is None and opened["pause"] is None
    assert await log(db) == ["shop_paused", "change_asked", "change_approved"]


async def test_nobody_approves_their_own(kojo, asked, ama, shop):
    for r in (await approve(kojo, asked), await refuse(kojo, asked)):
        assert r.status_code == 409
        assert "yourself" in r.json()["detail"]["message"]
    assert (await pay(ama, shop)).status_code == 409


async def test_approving_needs_a_new_code(efua, asked, db):
    code = efua[1].code(30)
    r = await approve(efua, asked, "000000")
    assert r.status_code == 400
    assert (await to_do(efua))["waiting"]
    # A failed try is in the log too, and backup codes are only for signing in
    r = await efua[0].post(f"{STAFF}/changes/{asked}/approve", json={})
    assert r.status_code == 422
    assert (await approve(efua, asked, code)).status_code == 200


async def test_refusing_needs_a_reason(kojo, efua, ama, shop, asked, db, outbox):
    assert (await refuse(efua, asked, " ")).status_code == 422
    r = await refuse(efua, asked, "Call them first")
    assert r.status_code == 200, r.text
    [mine] = (await to_do(kojo))["mine"]
    assert (mine["status"], mine["answer"]) == ("refused", "Call them first")
    assert (await pay(ama, shop)).status_code == 409
    assert outbox == []
    assert (await approve(efua, asked)).status_code == 409
    # So he can ask again
    assert (await ask(kojo, shop)).status_code == 201
    assert await log(db) == [
        "shop_paused",
        "change_asked",
        "change_refused",
        "change_asked",
    ]


async def test_taking_it_back(kojo, efua, shop, asked, db):
    assert (await take_back(efua, asked)).status_code == 404
    assert (await take_back(kojo, asked)).status_code == 200
    assert (await take_back(kojo, asked)).status_code == 409
    assert (await approve(efua, asked)).status_code == 409
    assert (await to_do(efua))["waiting"] == []
    assert (await to_do(kojo))["mine"][0]["status"] == "taken_back"
    assert (await log(db))[-1] == "change_taken_back"


async def test_one_open_request_for_each_shop(outbox, kojo, shop, asked):
    adwoa = await someone(outbox, "adwoa", StaffRole.COMPLIANCE, "10.0.0.7")
    for who in (kojo, adwoa):
        assert (await ask(who, shop)).status_code == 409


async def test_a_shop_that_is_not_paused_has_nothing_to_continue(kojo, shop):
    assert (await ask(kojo, shop)).status_code == 409


async def test_it_ends_after_7_days(kojo, efua, shop, asked, monkeypatch):
    def days(n):
        monkeypatch.setattr(changes, "utc_now", lambda: utc_now() + timedelta(days=n))

    days(6.99)
    assert (await to_do(efua))["waiting"]
    days(7.01)
    assert (await to_do(efua))["waiting"] == []
    assert (await to_do(kojo))["mine"][0]["status"] == "ended"
    assert (await approve(efua, asked)).status_code == 409
    assert (await take_back(kojo, asked)).status_code == 409
    assert (await efua[0].get(staff_shop(shop))).json()["request"] is None
    assert (await ask(kojo, shop)).status_code == 201


@pytest.mark.parametrize("role", [None, StaffRole.SUPPORT, StaffRole.FINANCE])
async def test_it_ends_when_the_person_who_asked_loses_the_role(
    efua, asked, shop, db, role, outbox
):
    await db.exec(
        update(User)
        .where(col(User.email) == "kojo@example.com")
        .values(staff_role=role)
    )
    await db.commit()
    assert (await to_do(efua))["waiting"] == []
    assert (await approve(efua, asked)).status_code == 409
    adwoa = await someone(outbox, "adwoa", StaffRole.COMPLIANCE, "10.0.0.7")
    assert (await ask(adwoa, shop)).status_code == 201


async def test_it_stays_ended_when_they_get_the_role_back(kojo, efua, shop, asked):
    for role in (StaffRole.SUPPORT, StaffRole.COMPLIANCE):
        await add_staff("kojo@example.com", role, "Kojo", "Owusu")
    assert (await approve(efua, asked)).status_code == 409
    assert (await to_do(kojo))["mine"][0]["status"] == "ended"


async def test_a_role_that_may_also_ask_keeps_the_request(efua, asked):
    await add_staff("kojo@example.com", StaffRole.ADMIN, "Kojo", "Owusu")
    assert (await approve(efua, asked)).status_code == 200


async def test_it_cannot_be_approved_when_the_pause_changed(kojo, efua, ama, shop):
    await pause(kojo, shop, "payouts")
    change = (await ask(kojo, shop)).json()["request"]["id"]
    await pause(efua, shop, "all", "Something else", True)
    assert (await to_do(efua))["waiting"] == []
    r = await approve(efua, change)
    assert r.status_code == 409 and "changed" in r.json()["detail"]["message"]
    assert (await pay(ama, shop)).status_code == 409
    assert (await to_do(kojo))["mine"][0]["status"] == "ended"
    assert (await ask(kojo, shop)).status_code == 201


async def test_two_approvals_at_once_make_the_change_once(
    kojo, efua, asked, outbox, db
):
    abena = await someone(outbox, "abena", StaffRole.ADMIN, "10.0.0.10")
    outbox.clear()
    replies = await asyncio.gather(
        approve(efua, asked), approve(abena, asked), approve(efua, asked)
    )
    assert sorted(r.status_code for r in replies) == [200, 409, 409]
    assert len(outbox) == 1
    assert (await log(db)).count("change_approved") == 1


async def test_pausing_and_approving_at_once_never_hang(kojo, efua, shop, asked):
    """They need the same shop and people, so they take them in the same order"""
    replies = await asyncio.gather(
        approve(efua, asked), pause(efua, shop), ask(kojo, shop), pause(kojo, shop)
    )
    assert all(r.status_code < 500 for r in replies)


async def test_oldest_first(kojo, efua, db, shop):
    from backend.app.merchants.service import new_merchant

    ids = [shop.split("/")[-1]]
    for name in ("Kofi", "Abena"):
        db.add(merchant := new_merchant(name))
        await db.commit()
        ids.append(str(merchant.id))
    for id in ids:
        assert (await pause(kojo, id)).status_code == 200
        assert (await ask(kojo, id)).status_code == 201
    waiting = (await to_do(efua))["waiting"]
    assert [w["shop"]["id"] for w in waiting] == ids
    mine = (await to_do(kojo))["mine"]
    assert [m["shop"]["id"] for m in mine] == ids[::-1]


# The log, and who may do what


async def test_the_log_keeps_the_reason_without_private_parts(kojo, efua, shop):
    await pause(kojo, shop, "all", "Call 024 412 3456 or ama@example.com by 2026-12-30")
    [line] = (await efua[0].get(f"{staff_shop(shop)}/activity")).json()["lines"][-1:]
    assert line["event"] == "shop_paused"
    assert "••• 3456" in line["detail"] and "am••• (an email)" in line["detail"]
    assert "2026-12-30" in line["detail"]
    assert "412" not in line["detail"] and "ama@" not in line["detail"]


async def test_a_reason_that_gets_longer_in_the_log(kojo, shop):
    """Every hidden email takes more room than it had"""
    assert (await pause(kojo, shop, reason="a@b " * 125)).status_code == 200


async def test_who_may_pause(outbox, shop, asked, db):
    for i, role in enumerate((StaffRole.SUPPORT, StaffRole.FINANCE)):
        yaw = await someone(outbox, f"yaw{i}", role, f"10.0.1.{i}")
        for r in (
            await pause(yaw, shop),
            await ask(yaw, shop),
            await approve(yaw, asked),
            await refuse(yaw, asked),
        ):
            assert r.status_code == 403
        assert (await take_back(yaw, asked)).status_code in (403, 404)
        found = await to_do(yaw)
        assert (found["waiting"], found["mine"]) == ([], [])
        # They see that it is paused, so they can help
        shown = (await yaw[0].get(staff_shop(shop))).json()
        assert shown["pause"]["reason"] == REASON
    assert await log(db) == ["shop_paused", "change_asked"]


async def test_for_shops_none_of_it_exists(ama, shop, asked):
    for who, status in (((ama, None), 404), ((client(), None), 401)):
        for r in (
            await pause(who, shop),
            await ask(who, shop),
            await approve(who, asked, "123456"),
            await refuse(who, asked),
            await take_back(who, asked),
            await who[0].get(f"{STAFF}/to-do"),
        ):
            assert r.status_code == status


async def test_what_does_not_exist(kojo):
    nowhere = f"/x/{uuid.uuid4()}"
    for r in (
        await pause(kojo, nowhere),
        await ask(kojo, nowhere),
        await approve(kojo, str(uuid.uuid4())),
        await refuse(kojo, str(uuid.uuid4())),
        await take_back(kojo, str(uuid.uuid4())),
    ):
        assert r.status_code == 404
