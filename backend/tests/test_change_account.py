"""Another payout account starts after 24 hours, so a thief can't redirect the next
payout at once"""

import asyncio
import uuid
from datetime import datetime, timedelta

import pytest
from loguru import logger
from sqlalchemy.exc import IntegrityError
from sqlmodel import col, select, update

from backend.app.auth.models import utc_now
from backend.app.merchants.models import MerchantMember, MerchantRole
from backend.app.merchants.service import new_merchant
from backend.app.payouts import payday
from backend.app.payouts.models import Payout, PayoutAccount
from backend.tests.conftest import client
from backend.tests.test_payout_account import (
    BANK,
    WALLET,
    add,
    confirm,
    look_up,
    send_code,
    set_role,
)
from backend.tests.test_payout_problems import use_again
from backend.tests.test_payouts import (
    MONDAY,
    SEVEN,
    after,
    arrive,
    at,
    next_payout,
    pay_if_due,
    payouts,
    sell,
)

DAY = timedelta(days=1)
OTHER = {"institution": "telecel", "number": "020 777 8888"}


async def page(who, shop) -> tuple[dict | None, dict | None]:
    r = await who.get(f"{shop}/payout-account")
    assert r.status_code == 200, r.text
    return r.json()["account"], r.json()["change"]


async def cancel(who, shop, id):
    return await who.post(f"{shop}/payout-account/{id}/cancel")


async def starts(db, id: str, when: datetime) -> None:
    await db.exec(
        update(PayoutAccount)
        .where(col(PayoutAccount.id) == uuid.UUID(id))
        .values(starts_at=when)
    )
    await db.commit()


@pytest.fixture
async def wallet(ama, shop, outbox) -> dict:
    return await add(ama, shop, outbox)


async def test_the_new_account_starts_after_a_day(ama, shop, wallet, outbox, db):
    assert wallet["starts_at"] is None  # the first one is used at once
    found = (await look_up(ama, shop, BANK)).json()
    assert found["holder_name"]
    assert await page(ama, shop) == (wallet, None)

    outbox.clear()
    bank = await add(ama, shop, outbox, BANK)
    wait = datetime.fromisoformat(bank["starts_at"]) - utc_now()
    assert timedelta(hours=23, minutes=59) < wait <= DAY
    assert await page(ama, shop) == (wallet, bank)

    email = outbox[-1]
    assert email.to == "ama@example.com"
    for text in ("Ama's Shop", "GCB Bank ••• 4567", "024 ••• 3456", "wasn't you"):
        assert text in email.body
    assert "(simulated name)" in email.body
    assert "101101004567" not in email.body and "244123456" not in email.body

    await starts(db, bank["id"], utc_now())
    assert await page(ama, shop) == (bank | {"starts_at": None}, None)


async def test_a_wrong_code_changes_nothing(ama, shop, wallet, outbox):
    id = (await look_up(ama, shop, BANK)).json()["id"]
    await send_code(ama, shop, id)
    wrong = "000000" if outbox[-1].code != "000000" else "111111"
    assert (await confirm(ama, shop, id, wrong)).status_code == 400
    assert await page(ama, shop) == (wallet, None)


@pytest.mark.parametrize("seconds,number", [(0, "••• 4567"), (1, "024 ••• 3456")])
async def test_seven_o_clock_decides(ama, shop, wallet, outbox, db, seconds, number):
    bank = await add(ama, shop, outbox, BANK)
    await starts(db, bank["id"], SEVEN + timedelta(seconds=seconds))
    await sell(ama, shop, db)
    # Also when we were down at 7:00
    assert await pay_if_due(SEVEN + timedelta(hours=3)) == 1
    [payout] = await payouts(ama, shop)
    assert payout["number"] == number


async def test_a_payout_finishes_where_it_was_sent(ama, shop, wallet, outbox, db):
    await sell(ama, shop, db)
    await pay_if_due(SEVEN)
    bank = await add(ama, shop, outbox, BANK)
    await starts(db, bank["id"], SEVEN)
    await add(ama, shop, outbox, OTHER)  # so the wallet is really gone
    await arrive(db)
    [payout] = await payouts(ama, shop)
    assert (payout["status"], payout["number"]) == ("paid", wallet["number"])


async def test_cancelling(ama, shop, wallet, outbox, db):
    bank = await add(ama, shop, outbox, BANK)
    assert (await cancel(ama, shop, bank["id"])).status_code == 200
    assert (await cancel(ama, shop, bank["id"])).status_code == 200  # repeated
    assert await page(ama, shop) == (wallet, None)
    # It never comes back by itself, or with the old code
    await starts(db, bank["id"], utc_now() - DAY)
    assert await page(ama, shop) == (wallet, None)
    assert (await send_code(ama, shop, bank["id"])).status_code == 404
    assert (await confirm(ama, shop, bank["id"], "123456")).status_code == 404
    # The same account can be asked for again, and waits again
    assert (await add(ama, shop, outbox, BANK))["starts_at"]


async def test_too_late_to_cancel(ama, shop, wallet, outbox, db):
    bank = await add(ama, shop, outbox, BANK)
    await starts(db, bank["id"], utc_now())
    assert (await cancel(ama, shop, bank["id"])).status_code == 409
    assert (await cancel(ama, shop, wallet["id"])).status_code == 409
    assert (await page(ama, shop))[0]["id"] == bank["id"]


async def test_another_change_replaces_the_first(ama, shop, wallet, outbox, db):
    bank = await add(ama, shop, outbox, BANK)
    await starts(db, bank["id"], utc_now() + timedelta(minutes=1))
    other = await add(ama, shop, outbox, OTHER)
    # The day starts again
    assert datetime.fromisoformat(other["starts_at"]) - utc_now() > DAY / 2
    assert await page(ama, shop) == (wallet, other)
    await starts(db, bank["id"], utc_now() - DAY)
    assert await page(ama, shop) == (wallet, other)


async def test_a_change_after_a_change(ama, shop, wallet, outbox, db):
    bank = await add(ama, shop, outbox, BANK)
    await starts(db, bank["id"], utc_now())
    other = await add(ama, shop, outbox, OTHER)
    bank["starts_at"] = None
    assert await page(ama, shop) == (bank, other)
    # And back to the first one
    await cancel(ama, shop, other["id"])
    again = await add(ama, shop, outbox, WALLET)
    assert again["id"] != wallet["id"]
    assert await page(ama, shop) == (bank, again)


async def test_the_same_account(ama, shop, wallet, outbox):
    r = await look_up(ama, shop, WALLET)
    assert r.status_code == 409
    assert "already" in r.json()["detail"]["message"]
    bank = await add(ama, shop, outbox, BANK)
    assert (await look_up(ama, shop, BANK)).status_code == 409
    assert await page(ama, shop) == (wallet, bank)


async def test_a_different_account_starts_stopped_payouts(
    ama, shop, outbox, db, monkeypatch
):
    old = await add(ama, shop, outbox, {"institution": "mtn", "number": "0244120001"})
    await sell(ama, shop, db)
    await pay_if_due(SEVEN)
    await arrive(db)
    new = await add(ama, shop, outbox)
    await starts(db, new["id"], SEVEN + DAY + timedelta(hours=2))
    # Not yet on Tuesday at 7:00, but on Wednesday
    now = at(after(MONDAY, 0), 12)
    assert (await next_payout(ama, shop, monkeypatch, now))["account"] == "stopped"
    monkeypatch.undo()
    assert await pay_if_due(SEVEN + DAY) == 0
    found = await next_payout(ama, shop, monkeypatch, now + DAY)
    assert (found["account"], found["day"]) == ("ready", "2027-01-13")
    monkeypatch.undo()
    # The old one is no longer used, whatever is said about it
    await starts(db, new["id"], utc_now() - DAY)
    assert (await use_again(ama, shop, old["id"])).status_code == 404
    assert await pay_if_due(SEVEN + 2 * DAY) == 1
    assert (await payouts(ama, shop))[0]["number"] == new["number"]


@pytest.mark.parametrize("hours,stopped", [(20, False), (30, True)])
async def test_the_email_when_the_old_account_fails(
    ama, shop, outbox, db, monkeypatch, hours, stopped
):
    """Payouts have not stopped if the new account is used the next morning"""
    await add(ama, shop, outbox, {"institution": "mtn", "number": "0244120001"})
    new = await add(ama, shop, outbox)
    await starts(db, new["id"], SEVEN + timedelta(hours=hours))
    await sell(ama, shop, db)
    await pay_if_due(SEVEN)
    outbox.clear()
    monkeypatch.setattr(payday, "utc_now", lambda: SEVEN + timedelta(hours=1))
    await arrive(db)
    [email] = outbox
    assert ("payouts have stopped" in email.body) == stopped
    assert ("024 ••• 3456" in email.body) != stopped


async def test_make_payday_acts_out_the_next_morning(
    ama, shop, wallet, outbox, db, monkeypatch
):
    bank = await add(ama, shop, outbox, BANK)
    await sell(ama, shop, db)
    monkeypatch.setattr(payday, "utc_now", lambda: at(MONDAY, 5))
    await starts(db, bank["id"], SEVEN)
    [payout] = await payday.pay_now()
    assert str(payout.account_id) == bank["id"]


async def test_many_changes_at_once(ama, shop, wallet, outbox, db):
    """Never two in use or two waiting, also while shops are being paid"""
    await sell(ama, shop, db)
    ids = []
    for details in (BANK, OTHER):
        id = (await look_up(ama, shop, details)).json()["id"]
        await send_code(ama, shop, id)
        ids.append((id, outbox[-1].code))
        # Looking up the next one forgets drafts, so keep this one
        await db.exec(
            update(PayoutAccount)
            .where(col(PayoutAccount.id) == uuid.UUID(id))
            .values(created_by=None)
        )
        await db.commit()
    me = (await db.exec(select(MerchantMember.user_id))).one()
    await db.exec(
        update(PayoutAccount)
        .where(col(PayoutAccount.confirmed_at).is_(None))
        .values(created_by=me)
    )
    await db.commit()
    replies = await asyncio.gather(
        *(confirm(ama, shop, id, code) for id, code in ids * 2),
        pay_if_due(SEVEN),
    )
    assert {r.status_code for r in replies[:-1]} <= {200, 404}
    in_use, change = await page(ama, shop)
    assert in_use == wallet
    assert change["id"] in [id for id, _ in ids]
    assert len((await db.exec(select(Payout))).all()) == 1


async def test_the_database_refuses_two(ama, shop, wallet, outbox, db):
    bank = await add(ama, shop, outbox, BANK)
    with pytest.raises(IntegrityError):
        await starts(db, bank["id"], None)
    await db.rollback()


async def test_a_broken_email_system_does_not_stop_a_change(
    ama, shop, wallet, outbox, monkeypatch
):
    id = (await look_up(ama, shop, BANK)).json()["id"]
    await send_code(ama, shop, id)
    code = outbox[-1].code
    lines: list[str] = []
    sink = logger.add(lambda line: lines.append(str(line)), level="ERROR")

    def broken(*args, **more):
        raise ConnectionError("ama@example.com")

    monkeypatch.setattr("backend.app.core.emails.messages.queue_email", broken)
    try:
        assert (await confirm(ama, shop, id, code)).status_code == 200
    finally:
        logger.remove(sink)
    assert len(lines) == 1 and "ama@example.com" not in lines[0]


@pytest.mark.parametrize("role", ["admin", "developer", "cashier"])
async def test_only_the_owner_changes_it(ama, shop, wallet, outbox, db, role):
    bank = await add(ama, shop, outbox, BANK)
    await set_role(db, MerchantRole(role))
    assert (await cancel(ama, shop, bank["id"])).status_code == 403
    assert (await look_up(ama, shop, OTHER)).status_code == 403
    if role == "admin":
        assert await page(ama, shop) == (wallet, bank)


async def test_another_shops_change(ama, shop, wallet, outbox, db):
    bank = await add(ama, shop, outbox, BANK)
    other = new_merchant("Kofi's Shop")
    db.add(other)
    await db.commit()
    theirs = f"/api/v1/merchants/{other.id}"
    assert (await cancel(ama, theirs, bank["id"])).status_code == 404
    me = (await db.exec(select(MerchantMember.user_id))).one()
    db.add(MerchantMember(user_id=me, merchant_id=other.id, role=MerchantRole.OWNER))
    await db.commit()
    assert (await cancel(ama, theirs, bank["id"])).status_code == 404
    assert (await cancel(client(), shop, bank["id"])).status_code == 401
    assert (await cancel(ama, shop, uuid.uuid4())).status_code == 404
    # A draft is nothing to cancel
    draft = (await look_up(ama, shop, OTHER)).json()["id"]
    assert (await cancel(ama, shop, draft)).status_code == 404
    assert (await page(ama, shop))[1] == bank
