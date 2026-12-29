"""When a payout doesn't go through, or has to wait for a check"""

import uuid
from datetime import timedelta

import pytest
from sqlmodel import select, update

from backend.app.auth.models import User
from backend.app.core.config import settings
from backend.app.ledger.models import AccountKind
from backend.app.merchants.models import MerchantMember, MerchantRole
from backend.app.merchants.service import new_merchant
from backend.app.payouts import payday
from backend.app.payouts.models import Payout, PayoutAccount, PayoutFailure
from backend.app.payouts.providers import PayoutResult, PayoutState
from backend.app.scripts import pay_now
from backend.tests.conftest import activated, client, log_in
from backend.tests.test_payments import balance, later, pay
from backend.tests.test_payout_account import account, add, set_role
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
    share,
    totals,
)

DAY = timedelta(days=1)


async def add_ending(ama, shop, outbox, ending):
    await add(ama, shop, outbox, {"institution": "mtn", "number": f"024412{ending}"})
    outbox.clear()


@pytest.fixture
async def refused(ama, shop, outbox, db):
    """Ama's shop, just after its account refused a payout"""
    await add_ending(ama, shop, outbox, "0001")
    await sell(ama, shop, db)
    await pay_if_due(SEVEN)
    await arrive(db)
    return shop


async def use_again(who, shop, id=None):
    id = id or (await account(who, shop))["id"]
    return await who.post(f"{shop}/payout-account/{id}/use-again")


async def test_payouts_stop_until_the_owner_confirms_again(
    ama, refused, db, outbox, monkeypatch
):
    shop = refused
    found = await next_payout(ama, shop, monkeypatch, at(MONDAY, 9))
    assert found["account"] == "stopped"
    assert found["failed"] == {"amount": share(100_00), "reason": "account"}
    assert found["amount"] == share(100_00)
    # Nothing is tried on that account any more, also when there is new money
    await sell(ama, shop, db, 50_00, at(MONDAY, 12))
    assert await pay_if_due(SEVEN + DAY) == 0
    assert await payday.pay_now() == []
    assert await balance(ama, shop) == share(100_00) + share(50_00)

    # The account works again
    await db.exec(update(PayoutAccount).values(number="233244123456"))
    await db.commit()
    r = await use_again(ama, shop)
    assert r.status_code == 200, r.text
    assert (await use_again(ama, shop)).status_code == 200  # safe to repeat
    found = await next_payout(ama, shop, monkeypatch, at(MONDAY + DAY, 9))
    assert found["account"] == "ready"
    assert await pay_if_due(SEVEN + 2 * DAY) == 1
    await arrive(db, SEVEN + 2 * DAY)
    latest = (await payouts(ama, shop))[0]
    assert latest["status"] == "paid"
    assert latest["amount"] == share(100_00) + share(50_00)
    assert (await next_payout(ama, shop, monkeypatch, at(MONDAY, 9)))["failed"] is None


async def test_it_stops_again_when_it_fails_again(ama, refused, db, outbox):
    await use_again(ama, refused)
    assert await pay_if_due(SEVEN + DAY) == 1
    await arrive(db, SEVEN + DAY)
    assert [p["status"] for p in await payouts(ama, refused)] == ["failed", "failed"]
    assert await pay_if_due(SEVEN + 2 * DAY) == 0
    assert len(outbox) == 2
    assert await balance(ama, refused) == share(100_00)


async def test_other_failures_are_tried_again(ama, shop, db, outbox, monkeypatch):
    await add_ending(ama, shop, outbox, "0002")
    await sell(ama, shop, db)
    await pay_if_due(SEVEN)
    await arrive(db)
    found = await next_payout(ama, shop, monkeypatch, at(MONDAY, 9))
    assert found["account"] == "ready"
    assert found["failed"] == {"amount": share(100_00), "reason": "provider"}
    # Not again the same day
    assert await pay_if_due(at(MONDAY, 12)) == 0
    assert await pay_if_due(SEVEN + DAY) == 1
    first, second = reversed(await payouts(ama, shop))
    assert first["id"] != second["id"]
    # Old news once the next one is on its way
    found = await next_payout(ama, shop, monkeypatch, at(MONDAY + DAY, 9))
    assert found["failed"] is None


@pytest.mark.parametrize(
    "ending,why,what_next",
    [
        ("0001", "couldn't receive", "use it again"),
        ("0002", "went wrong", "next working day"),
    ],
)
async def test_the_owner_gets_one_email_about_a_failure(
    ama, shop, db, outbox, ending, why, what_next
):
    await add_ending(ama, shop, outbox, ending)
    await sell(ama, shop, db)
    await pay_if_due(SEVEN)
    assert outbox == []
    await arrive(db)
    payout = (await db.exec(select(Payout))).one()
    failed = PayoutResult(PayoutState.FAILED, reason=PayoutFailure.ACCOUNT)
    await payday.apply_result(payout.id, failed)
    await payday.apply_result(payout.id, failed)
    [email] = outbox
    assert email.to == "ama@example.com"
    for text in ("Ama's Shop", "GHS 98.05", why, what_next, "imulated"):
        assert text in email.body
    assert f"024 ••• {ending}" in email.body
    assert f"024412{ending}" not in email.body
    # The money came back once
    assert await balance(ama, shop) == share(100_00)
    assert (await totals(db))[AccountKind.IN_TRANSIT] == 0


async def test_only_the_owner_gets_emails(ama, shop, db, outbox):
    await activated(outbox, "esi@example.com")
    esi = (await db.exec(select(User).where(User.email == "esi@example.com"))).one()
    db.add(
        MerchantMember(
            user_id=esi.id,
            merchant_id=uuid.UUID(shop.split("/")[-1]),
            role=MerchantRole.ADMIN,
        )
    )
    await db.commit()
    await add_ending(ama, shop, outbox, "0001")
    await sell(ama, shop, db)
    await pay_if_due(SEVEN)
    await arrive(db)
    assert [e.to for e in outbox] == ["ama@example.com"]


async def test_a_broken_email_system_changes_nothing(
    ama, shop, db, outbox, monkeypatch
):
    await add_ending(ama, shop, outbox, "0001")
    await sell(ama, shop, db)
    await pay_if_due(SEVEN)

    def broken(*args, **more):
        raise ConnectionError

    monkeypatch.setattr("backend.app.core.emails.messages.queue_email", broken)
    await arrive(db)
    assert (await payouts(ama, shop))[0]["status"] == "failed"
    assert await balance(ama, shop) == share(100_00)
    # Large ones, too: the run is finished for the day
    monkeypatch.setattr(settings, "CHECK_PAYOUTS_ABOVE", 1)
    await use_again(ama, shop)
    assert await pay_if_due(SEVEN + DAY) == 1
    assert await pay_if_due(SEVEN + DAY) == 0


async def test_the_limit_is_twenty_thousand():
    assert settings.CHECK_PAYOUTS_ABOVE == 20_000_00


async def test_a_large_payout_waits_for_a_check(
    ama, shop, db, outbox, monkeypatch, capsys
):
    await add_ending(ama, shop, outbox, "3456")
    monkeypatch.setattr(settings, "CHECK_PAYOUTS_ABOVE", share(100_00))
    await sell(ama, shop, db)
    await pay_if_due(SEVEN)
    await arrive(db)
    # Exactly the limit is sent
    assert [p["status"] for p in await payouts(ama, shop)] == ["paid"]
    assert outbox == []

    await sell(ama, shop, db, 100_60, at(MONDAY, 12))
    assert await pay_if_due(SEVEN + DAY) == 1
    [email] = outbox
    assert email.to == "ama@example.com"
    for text in ("Ama's Shop", "GHS 98.64", "check", "imulated"):
        assert text in email.body
    for days in (1, 2):
        assert await arrive(db, SEVEN + days * DAY) == 0  # nobody was asked to pay it
    [large, _] = await payouts(ama, shop)
    assert large["status"] == "waiting"
    assert large["completed_at"] is None
    # Set aside, so it can't go out again or be spent
    assert await balance(ama, shop) == 0
    assert (await totals(db))[AccountKind.IN_TRANSIT] == -share(100_60)
    found = await next_payout(ama, shop, monkeypatch, at(after(MONDAY, 1), 9))
    assert found["waiting"] == share(100_60)
    assert found["amount"] == 0

    # Later money still goes out
    await sell(ama, shop, db, 50_00, at(after(MONDAY, 1), 12))
    assert await pay_if_due(SEVEN + 2 * DAY) == 1
    assert (await payouts(ama, shop))[0]["status"] == "sending"
    assert len(outbox) == 1


async def test_make_payday_says_what_waits(ama, shop, db, outbox, monkeypatch, capsys):
    await add_ending(ama, shop, outbox, "3456")
    monkeypatch.setattr(settings, "CHECK_PAYOUTS_ABOVE", 10_00)
    await pay(ama, shop)
    await later(db, 10)
    await pay_now.main()
    out = capsys.readouterr().out
    assert "waits for a check" in out and "Sent" not in out


async def test_the_state_of_the_account(ama, shop, outbox, monkeypatch):
    now = at(MONDAY, 9)
    found = await next_payout(ama, shop, monkeypatch, now)
    assert (found["account"], found["failed"], found["waiting"]) == ("none", None, 0)
    await add_ending(ama, shop, outbox, "3456")
    assert (await next_payout(ama, shop, monkeypatch, now))["account"] == "ready"


@pytest.mark.parametrize("role", ["admin", "developer", "cashier"])
async def test_only_the_owner_confirms_again(ama, refused, db, role):
    id = (await account(ama, refused))["id"]
    await set_role(db, MerchantRole(role))
    assert (await use_again(ama, refused, id)).status_code == 403
    # Admins see the messages, the others don't
    r = await ama.get(f"{refused}/payouts/next")
    assert r.status_code == (200 if role == "admin" else 403)
    assert (await pay_if_due(SEVEN + DAY)) == 0


async def test_confirming_another_shops_account(ama, refused, outbox, db):
    id = (await account(ama, refused))["id"]
    await activated(outbox, "kofi@example.com")
    kofi = await log_in(outbox, "kofi@example.com")
    assert (await use_again(kofi, refused, id)).status_code == 404
    assert (await use_again(client(), refused, id)).status_code == 401
    # Under another shop of mine, one that isn't confirmed, or one that never was
    other = new_merchant("Another")
    db.add(other)
    await db.commit()
    me = (await db.exec(select(User.id).where(User.email == "ama@example.com"))).one()
    db.add(MerchantMember(user_id=me, merchant_id=other.id, role=MerchantRole.OWNER))
    await db.commit()
    mine = f"/api/v1/merchants/{other.id}"
    assert (await use_again(ama, mine, id)).status_code == 404
    assert (await use_again(ama, refused, uuid.uuid4())).status_code == 404
    assert (await pay_if_due(SEVEN + DAY)) == 0
