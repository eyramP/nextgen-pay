"""Finance or an admin checks a large payout before it is sent, or refuses it"""

import asyncio
import uuid
from datetime import timedelta

import pytest
from sqlmodel import col, select, update

from backend.app.auth.models import StaffRole, utc_now
from backend.app.auth.service import get_user_by_email
from backend.app.core.config import settings
from backend.app.core.db import async_session
from backend.app.ledger.models import AccountKind
from backend.app.merchants.models import MerchantMember, MerchantRole
from backend.app.payouts import payday
from backend.app.payouts.models import Payout, PayoutAccount
from backend.app.payouts.providers import ProviderUnavailable
from backend.app.payouts.simulator import SimulatedPayouts
from backend.app.scripts.add_staff import add_staff
from backend.app.staff.changes import end_those_of
from backend.app.staff.models import Activity, Authenticator
from backend.tests.conftest import client
from backend.tests.test_change_account import starts
from backend.tests.test_moneycheck import compare
from backend.tests.test_pausing import (
    approve as approve_change,
)
from backend.tests.test_pausing import (
    ask,
    home,
    pause,
    someone,
    staff_shop,
    to_do,
)
from backend.tests.test_payments import balance
from backend.tests.test_payout_account import BANK, add
from backend.tests.test_payouts import arrive, payouts, sell, share, totals
from backend.tests.test_refunds import refund

STAFF = "/api/v1/staff"
AMOUNT = share(200_00)


@pytest.fixture(autouse=True)
def limits(monkeypatch):
    monkeypatch.setattr(settings, "CHECK_PAYOUTS_ABOVE", 100_00)
    monkeypatch.setattr(settings, "TWO_CHECKS_ABOVE", 300_00)


@pytest.fixture
async def kojo(outbox):
    """He works in compliance"""
    return await someone(outbox, "kojo", StaffRole.COMPLIANCE, "10.0.0.8")


@pytest.fixture
async def efua(outbox):
    return await someone(outbox, "efua", StaffRole.ADMIN, "10.0.0.9")


@pytest.fixture
async def abena(outbox):
    """She works in finance"""
    return await someone(outbox, "abena", StaffRole.FINANCE, "10.0.0.11")


@pytest.fixture
async def yaa(outbox):
    """In finance, too"""
    return await someone(outbox, "yaa", StaffRole.FINANCE, "10.0.0.12")


async def start(ama, shop, db, amount=200_00) -> str:
    await sell(ama, shop, db, amount, when=utc_now())
    [payout] = await payday.pay_now()
    assert payout.status == "waiting"
    return str(payout.id)


@pytest.fixture
async def waiting(ama, shop, outbox, db) -> str:
    await add(ama, shop, outbox)
    id = await start(ama, shop, db)
    outbox.clear()
    return id


async def look(who, id: str) -> dict:
    [found] = [p for p in (await to_do(who))["payouts"] if p["id"] == id]
    return found


async def approve(who, id: str, account_id=None, code=None):
    account_id = account_id or (await look(who, id))["account"]["id"]
    return await who[0].post(
        f"{STAFF}/payouts/{id}/approve",
        json={"code": code or who[1].code(30), "account_id": account_id},
    )


async def refuse(who, id: str, reason="The sales look made up", about_fraud=False):
    return await who[0].post(
        f"{STAFF}/payouts/{id}/refuse",
        json={"reason": reason, "about_fraud": about_fraud},
    )


async def forget_last_code(db) -> None:
    """As if half a minute went by, so the same code works again"""
    await db.exec(update(Authenticator).values(last_step=0))
    await db.commit()


async def log(db) -> list[tuple[str, str | None]]:
    lines = await db.exec(
        select(Activity)
        .where(col(Activity.event).like("payout_%"))
        .order_by(col(Activity.id))
        .execution_options(populate_existing=True)
    )
    return [(line.event, line.detail) for line in lines]


# What they see


async def test_what_helps_to_decide(abena, ama, shop, outbox, db, monkeypatch):
    await add(ama, shop, outbox)
    monkeypatch.setattr(settings, "CHECK_PAYOUTS_ABOVE", 500_00)
    for amount in (20_00, 40_00):
        await sell(ama, shop, db, amount, when=utc_now())
        await payday.pay_now()
        await arrive(db, utc_now())
    monkeypatch.setattr(settings, "CHECK_PAYOUTS_ABOVE", 100_00)
    id = await start(ama, shop, db)
    found = await look(abena, id)
    assert found["shop"]["business_name"] == "Ama's Shop"
    assert (found["amount"], found["sales"]) == (AMOUNT, 200_00)
    assert found["fees"] == 200_00 - AMOUNT
    assert found["account"]["number"] == "024 ••• 3456"
    assert found["account"]["since"] and not found["account"]["stopped"]
    assert found["usual"] == {
        "count": 2,
        "average": (share(20_00) + share(40_00)) // 2,
        "largest": share(40_00),
    }
    assert (found["checks_needed"], found["approved_by"]) == (1, [])
    assert found["paused"] is False
    assert "0244123456" not in str(found)


async def test_oldest_first(abena, ama, shop, waiting, db):
    second = await start(ama, shop, db)
    assert [p["id"] for p in (await to_do(abena))["payouts"]] == [waiting, second]


# Approving


async def test_approving_sends_it_at_once(abena, ama, shop, waiting, outbox, db):
    r = await approve(abena, waiting)
    assert r.status_code == 200, r.text
    assert (await payouts(ama, shop))[0]["status"] == "sending"
    assert (await to_do(abena))["payouts"] == []
    assert await arrive(db, utc_now()) == 1
    assert (await payouts(ama, shop))[0]["status"] == "paid"
    assert (await totals(db))[AccountKind.IN_TRANSIT] == 0
    news = (await ama.get("/api/v1/notifications/all")).json()["news"]
    assert news[0]["title"] == "Payout of GHS 196.10 sent"
    assert await log(db) == [("payout_approved", "GHS 196.10")]


async def test_it_needs_a_new_code(abena, waiting, ama, shop):
    account = (await look(abena, waiting))["account"]["id"]
    r = await abena[0].post(
        f"{STAFF}/payouts/{waiting}/approve", json={"account_id": account}
    )
    assert r.status_code == 422
    assert (await approve(abena, waiting, code="000000")).status_code == 400
    assert (await payouts(ama, shop))[0]["status"] == "waiting"


async def test_two_people_for_a_very_large_one(abena, yaa, ama, shop, outbox, db):
    await add(ama, shop, outbox)
    id = await start(ama, shop, db, 400_00)
    assert (await look(abena, id))["checks_needed"] == 2
    assert (await approve(abena, id)).status_code == 200
    assert (await payouts(ama, shop))[0]["status"] == "waiting"
    found = await look(abena, id)
    assert found["approved_by"] == ["Efua Owusu"] and found["approved_by_me"]
    # Not twice by the same person
    assert (await approve(abena, id, code=abena[1].code(60))).status_code == 409
    assert (await payouts(ama, shop))[0]["status"] == "waiting"

    assert not (await look(yaa, id))["approved_by_me"]
    assert (await approve(yaa, id)).status_code == 200
    assert (await payouts(ama, shop))[0]["status"] == "sending"
    assert [event for event, _ in await log(db)] == ["payout_approved"] * 2


async def test_exactly_the_limit_needs_one(abena, ama, shop, outbox, db, monkeypatch):
    assert type(settings).model_fields["TWO_CHECKS_ABOVE"].default == 100_000_00
    await add(ama, shop, outbox)
    monkeypatch.setattr(settings, "TWO_CHECKS_ABOVE", AMOUNT)
    id = await start(ama, shop, db)
    assert (await look(abena, id))["checks_needed"] == 1


@pytest.mark.parametrize("back", [False, True])
async def test_an_approval_ends_with_the_role(abena, yaa, ama, shop, outbox, db, back):
    await add(ama, shop, outbox)
    id = await start(ama, shop, db, 400_00)
    await approve(abena, id)
    await add_staff("abena@example.com", StaffRole.SUPPORT, "Abena", "Owusu")
    if back:
        await add_staff("abena@example.com", StaffRole.FINANCE, "Abena", "Owusu")
    assert (await look(yaa, id))["approved_by"] == []
    assert (await approve(yaa, id)).status_code == 200
    assert (await payouts(ama, shop))[0]["status"] == "waiting"


async def test_an_approval_ends_when_an_admin_removes_them(
    abena, yaa, efua, ama, shop, outbox, db
):
    await add(ama, shop, outbox)
    id = await start(ama, shop, db, 400_00)
    await approve(abena, id)
    people = (await efua[0].get(f"{STAFF}/people")).json()
    [abenas] = [p["id"] for p in people if p["email"] == "abena@example.com"]
    r = await efua[0].post(
        f"{STAFF}/people/{abenas}/remove", json={"code": efua[1].code(30)}
    )
    assert r.status_code == 200, r.text
    assert (await look(yaa, id))["approved_by"] == []
    await approve(yaa, id)
    assert (await payouts(ama, shop))[0]["status"] == "waiting"


async def test_someone_who_is_being_removed(abena, yaa, ama, shop, outbox, db):
    """The second approval waits until it is clear whether the first one still counts"""
    await add(ama, shop, outbox)
    id = await start(ama, shop, db, 400_00)
    await approve(abena, id)
    account = (await look(yaa, id))["account"]["id"]
    async with async_session() as other:
        user = await get_user_by_email("abena@example.com", other)
        user.staff_role = None
        other.add(user)
        await end_those_of(user, other)
        await other.flush()
        second = asyncio.create_task(approve(yaa, id, account))
        await asyncio.sleep(0.5)
        assert not second.done()
        await other.commit()
    assert (await second).status_code == 200
    assert (await payouts(ama, shop))[0]["status"] == "waiting"


async def change_account(ama, shop, outbox, db) -> None:
    changed = await add(ama, shop, outbox, BANK)
    account = (await ama.get(f"{shop}/payout-account")).json()["change"]
    assert changed and account
    await starts(db, account["id"], utc_now() - timedelta(minutes=1))


async def test_a_changed_account_starts_again(abena, yaa, ama, shop, outbox, db):
    await add(ama, shop, outbox)
    id = await start(ama, shop, db, 400_00)
    old = (await look(yaa, id))["account"]["id"]
    assert (await approve(abena, id)).status_code == 200
    await change_account(ama, shop, outbox, db)

    r = await approve(yaa, id, account_id=old)
    assert r.status_code == 409 and "account" in r.json()["detail"]["message"]
    found = await look(yaa, id)
    assert found["approved_by"] == [] and "4567" in found["account"]["number"]
    assert (await approve(yaa, id)).status_code == 200
    assert (await payouts(ama, shop))[0]["status"] == "waiting"
    # She may again, for the new one
    await forget_last_code(db)
    assert (await approve(abena, id)).status_code == 200
    [sent] = await payouts(ama, shop)
    assert sent["status"] == "sending" and "4567" in sent["number"]


async def test_a_change_that_has_not_started(abena, ama, shop, waiting, outbox):
    await add(ama, shop, outbox, BANK)
    found = await look(abena, waiting)
    assert found["account"]["number"] == "024 ••• 3456"
    assert found["account"]["changes_at"]
    assert (await approve(abena, waiting)).status_code == 200


async def test_without_a_working_account(abena, waiting, db):
    await db.exec(update(PayoutAccount).values(stopped_at=utc_now()))
    await db.commit()
    assert (await look(abena, waiting))["account"]["stopped"]
    assert (await approve(abena, waiting)).status_code == 409


async def test_not_while_payouts_are_paused(kojo, abena, ama, shop, waiting):
    await pause(kojo, shop)
    assert (await look(abena, waiting))["paused"]
    r = await approve(abena, waiting)
    assert r.status_code == 409 and "paused" in r.json()["detail"]["message"]
    assert (await payouts(ama, shop))[0]["status"] == "waiting"


async def test_one_that_waited_for_days_is_not_lost(abena, ama, shop, outbox, db):
    """0006 never reaches the company, so it goes back a minute after it was sent"""
    await add(ama, shop, outbox, {"institution": "mtn", "number": "0244120006"})
    id = await start(ama, shop, db)
    await db.exec(update(Payout).values(created_at=utc_now() - timedelta(days=3)))
    await db.commit()
    assert (await approve(abena, id)).status_code == 200
    assert await arrive(db, utc_now() - timedelta(seconds=50)) == 1
    assert (await payouts(ama, shop))[0]["status"] == "sending"
    assert (await compare()).late == 0
    assert await arrive(db, utc_now() + timedelta(minutes=2)) == 1
    [payout] = await payouts(ama, shop)
    assert (payout["status"], payout["failure_reason"]) == ("failed", "not_sent")
    assert await balance(ama, shop) == AMOUNT


async def test_a_lost_answer_after_approving(
    abena, ama, shop, waiting, db, monkeypatch
):
    send, asked = SimulatedPayouts.send, []

    async def lost(self, reference, *args):
        asked.append(reference)
        await send(self, reference, *args)
        raise ProviderUnavailable

    monkeypatch.setattr(SimulatedPayouts, "send", lost)
    assert (await approve(abena, waiting)).status_code == 200
    assert (await payouts(ama, shop))[0]["status"] == "sending"
    await arrive(db, utc_now())
    assert (await payouts(ama, shop))[0]["status"] == "paid"
    assert len(asked) == 1
    assert (await totals(db))[AccountKind.IN_TRANSIT] == 0


# Refusing


async def test_refusing(abena, ama, shop, waiting, outbox, db):
    r = await refuse(abena, waiting)
    assert r.status_code == 200, r.text
    [payout] = await payouts(ama, shop)
    assert (payout["status"], payout["failure_reason"]) == ("failed", "refused")
    assert payout["completed_at"]
    assert await balance(ama, shop) == AMOUNT
    assert (await totals(db))[AccountKind.IN_TRANSIT] == 0
    # The next run leaves it alone
    assert await payday.pay_now() == []
    shown = (await home(ama, shop))["pause"]
    assert (shown["level"], shown["reason"]) == ("payouts", "The sales look made up")
    [email] = outbox
    assert email.to == "ama@example.com"
    for text in ("GHS 196.10", "The sales look made up", "paused", "help@example.com"):
        assert text in email.body
    news = (await ama.get("/api/v1/notifications")).json()["news"]
    assert news[0]["problem"] and "wasn't sent" in news[0]["title"]
    assert "made up" not in str(news)
    assert await log(db) == [("payout_refused", "GHS 196.10. The sales look made up")]


async def test_about_fraud_the_shop_never_reads_why(
    abena, ama, shop, waiting, outbox, db
):
    await refuse(abena, waiting, "Zebra scheme", about_fraud=True)
    [email] = outbox
    replies = [
        await ama.get(path)
        for path in (f"{shop}/home", f"{shop}/payouts", f"{shop}/payouts/next")
    ]
    for text in [email.body, *(r.text for r in replies)]:
        assert "Zebra" not in text and "fraud" not in text.lower()
    assert "about fraud" in (await log(db))[0][1]


async def test_refusing_needs_a_reason(abena, waiting):
    assert (await refuse(abena, waiting, "  ")).status_code == 422


async def test_a_pause_by_compliance_stays_as_it_was(
    kojo, abena, ama, shop, waiting, outbox
):
    await pause(kojo, shop, "all", "Stolen cards", about_fraud=True)
    outbox.clear()
    assert (await refuse(abena, waiting)).status_code == 200
    assert (await home(ama, shop))["pause"]["level"] == "all"
    assert await balance(ama, shop) == AMOUNT
    # So letting it continue is still not up to finance
    assert (await ask(abena, shop)).status_code == 403


async def test_finance_lets_it_continue(abena, yaa, ama, shop, waiting, db):
    await refuse(abena, waiting)
    opened = (await abena[0].get(staff_shop(shop))).json()
    assert opened["pause"]["by_check"]
    r = await ask(abena, shop)
    assert r.status_code == 201, r.text
    [change] = (await to_do(yaa))["waiting"]
    assert (await approve_change(yaa, change["id"])).status_code == 200
    [payout] = await payday.pay_now()
    assert payout.amount == AMOUNT


async def test_finance_may_not_when_compliance_went_further(
    kojo, abena, yaa, shop, waiting
):
    await refuse(abena, waiting)
    change = (await ask(abena, shop)).json()["request"]["id"]
    assert (await pause(kojo, shop, "all")).status_code == 200
    assert (await to_do(yaa))["waiting"] == []
    assert (await approve_change(yaa, change)).status_code == 403
    assert (await ask(abena, shop)).status_code == 403


async def test_finance_does_not_see_other_pauses(kojo, abena, shop):
    await pause(kojo, shop)
    await ask(kojo, shop)
    assert (await to_do(abena))["waiting"] == []


# At once


async def test_two_approvals_at_once(abena, yaa, ama, shop, waiting, db, monkeypatch):
    send, asked = SimulatedPayouts.send, []

    async def counting(self, reference, *args):
        asked.append(reference)
        return await send(self, reference, *args)

    monkeypatch.setattr(SimulatedPayouts, "send", counting)
    account = (await look(abena, waiting))["account"]["id"]
    replies = await asyncio.gather(
        *(approve(who, waiting, account) for who in (abena, yaa))
    )
    assert sorted(r.status_code for r in replies) == [200, 409]
    assert len(asked) == 1
    await arrive(db, utc_now())
    assert (await totals(db))[AccountKind.IN_TRANSIT] == 0


async def test_an_approval_and_a_refusal_at_once(abena, yaa, ama, shop, waiting, db):
    account = (await look(abena, waiting))["account"]["id"]
    replies = await asyncio.gather(
        approve(abena, waiting, account), refuse(yaa, waiting), refuse(yaa, waiting)
    )
    assert sorted(r.status_code for r in replies) == [200, 409, 409]
    sent = replies[0].status_code == 200
    await arrive(db, utc_now())
    assert (await payouts(ama, shop))[0]["status"] == ("paid" if sent else "failed")
    assert await balance(ama, shop) == (0 if sent else AMOUNT)
    assert (await totals(db))[AccountKind.IN_TRANSIT] == 0


async def test_a_refund_during_the_check(abena, ama, shop, waiting, db):
    """What waits is set aside, so a refund uses what came in later"""
    sold = await sell(ama, shop, db, 50_00, when=utc_now())
    assert (await refund(ama, shop, sold, 20_00)).status_code == 201
    left = await balance(ama, shop)
    assert (await refuse(abena, waiting)).status_code == 200
    assert await balance(ama, shop) == left + AMOUNT


# Access


@pytest.mark.parametrize("role", [StaffRole.SUPPORT, StaffRole.COMPLIANCE])
async def test_other_roles(abena, outbox, waiting, role):
    account = (await look(abena, waiting))["account"]["id"]
    kofi = await someone(outbox, "kofi", role, "10.0.0.13")
    assert (await to_do(kofi))["payouts"] == []
    assert (await approve(kofi, waiting, account)).status_code == 403
    assert (await refuse(kofi, waiting)).status_code == 403


async def test_admins_too(efua, waiting):
    assert (await approve(efua, waiting)).status_code == 200


async def test_for_shops_none_of_it_exists(ama, waiting, abena):
    account = (await look(abena, waiting))["account"]["id"]
    for who, status in (((ama, None), 404), ((client(), None), 401)):
        r = await approve(who, waiting, account, "123456")
        assert r.status_code == status
        assert (await refuse(who, waiting)).status_code == status


async def test_what_is_not_waiting(abena, ama, shop, waiting):
    account = (await look(abena, waiting))["account"]["id"]
    nowhere = str(uuid.uuid4())
    assert (await approve(abena, nowhere, account)).status_code == 404
    assert (await refuse(abena, nowhere)).status_code == 404
    assert (await approve(abena, waiting, account)).status_code == 200
    assert (await refuse(abena, waiting)).status_code == 409
    code = abena[1].code(60)
    assert (await approve(abena, waiting, account, code)).status_code == 409


async def test_a_cashier_does_not_hear_of_it(abena, ama, shop, waiting, db):
    await refuse(abena, waiting)
    await db.exec(update(MerchantMember).values(role=MerchantRole.CASHIER))
    await db.commit()
    assert "wasn't sent" not in (await ama.get("/api/v1/notifications")).text
