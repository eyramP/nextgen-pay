"""An admin needs nobody's approval, only a new code from their own app. Everyone else
still asks a colleague"""

import asyncio

import pytest

from backend.app.auth.models import StaffRole
from backend.app.core.config import settings
from backend.tests.test_adding_staff import change_role
from backend.tests.test_changing_terms import USUAL, WHY, ask_fee, limits, log, now
from backend.tests.test_checking_payouts import approve as approve_payout
from backend.tests.test_checking_payouts import forget_last_code, look, start
from backend.tests.test_pausing import (
    approve,
    ask,
    pause,
    someone,
    staff_shop,
    to_do,
)
from backend.tests.test_payments import pay
from backend.tests.test_payout_account import add
from backend.tests.test_payouts import payouts

RAISED = (2_000_00, 9_000_00)


@pytest.fixture
async def efua(outbox):
    return await someone(outbox, "efua", StaffRole.ADMIN, "10.0.0.9")


@pytest.fixture
async def esi(outbox):
    return await someone(outbox, "esi", StaffRole.ADMIN, "10.0.0.6")


@pytest.fixture
async def abena(outbox):
    return await someone(outbox, "abena", StaffRole.FINANCE, "10.0.0.11")


@pytest.fixture
async def kojo(outbox):
    return await someone(outbox, "kojo", StaffRole.COMPLIANCE, "10.0.0.8")


def code_of(who) -> str:
    return who[1].code(30)


# Shops


async def test_another_fee(efua, ama, shop, db, outbox):
    outbox.clear()
    r = await ask_fee(efua, shop, code=code_of(efua))
    assert r.status_code == 201, r.text
    assert r.json()["fee_bps"] == 150 and r.json()["fee_request"] is None
    assert await now(db) == (150, *USUAL)
    assert [m.to for m in outbox] == ["ama@example.com"]
    assert WHY not in outbox[0].body
    assert await log(db) == [("change_made", f"Fee 1.95% to 1.5%. {WHY}")]
    found = await to_do(efua)
    assert (found["waiting"], found["mine"]) == ([], [])


async def test_higher_limits(efua, ama, shop, db):
    r = await limits(efua, shop, *RAISED, code=code_of(efua))
    assert r.status_code == 200, r.text
    assert r.json()["limits_request"] is None
    assert await now(db) == (195, *RAISED)
    assert (await pay(ama, shop, amount=1_500_00)).status_code == 201
    assert [event for event, _ in await log(db)] == ["change_made"]


async def test_lower_limits_need_no_code(efua, shop, db):
    assert (await limits(efua, shop, 500_00, 500_00)).status_code == 200
    assert await now(db) == (195, 500_00, 500_00)
    assert [event for event, _ in await log(db)] == ["limits_lowered"]


async def test_letting_a_shop_continue(efua, ama, shop, db, outbox):
    await pause(efua, shop, "all")
    outbox.clear()
    r = await ask(efua, shop, code=code_of(efua))
    assert r.status_code == 201, r.text
    assert r.json()["pause"] is None and r.json()["request"] is None
    assert (await pay(ama, shop)).status_code == 201
    assert [m.to for m in outbox] == ["ama@example.com"]
    assert [event for event, _ in await log(db)] == ["shop_paused", "change_made"]


async def test_nothing_changes_without_a_right_code(efua, shop, db):
    await pause(efua, shop)
    for code in (None, "", "000000"):
        for r in (
            await ask_fee(efua, shop, code=code),
            await limits(efua, shop, *RAISED, code=code),
            await ask(efua, shop, code=code),
        ):
            assert r.status_code in (400, 422), r.text
    assert await now(db) == (195, *USUAL)
    opened = (await efua[0].get(staff_shop(shop))).json()
    assert opened["pause"] and opened["request"] is None
    assert [event for event, _ in await log(db)] == ["shop_paused"]


async def test_a_code_counts_once(efua, shop, db):
    code = code_of(efua)
    assert (await ask_fee(efua, shop, code=code)).status_code == 201
    assert (await ask_fee(efua, shop, 100, code=code)).status_code == 400
    assert (await now(db))[0] == 150


async def test_what_cannot_be_done_uses_no_code(efua, shop):
    code = code_of(efua)
    assert (await ask_fee(efua, shop, 195, code=code)).status_code == 409
    assert (await ask(efua, shop, code=code)).status_code == 409
    assert (
        await limits(efua, shop, *RAISED, seen=(1, 1), code=code)
    ).status_code == 409
    assert (await ask_fee(efua, shop, code=code)).status_code == 201


async def test_the_borders_are_the_same(efua, shop, db):
    assert (await ask_fee(efua, shop, 501, code=code_of(efua))).status_code == 400
    r = await limits(efua, shop, 6_000_00, 5_000_00, code=code_of(efua))
    assert r.status_code == 400
    assert await now(db) == (195, *USUAL)


async def test_it_ends_what_a_colleague_asked_for(efua, abena, shop, db):
    asked = (await ask_fee(abena, shop)).json()["fee_request"]["id"]
    # Even when it is the same fee
    r = await ask_fee(efua, shop, code=code_of(efua))
    assert r.status_code == 201 and r.json()["fee_request"] is None
    assert (await to_do(abena))["mine"][0]["status"] == "ended"
    assert (await approve(efua, asked)).status_code == 409
    # Also once the fee is what it was when they asked
    await forget_last_code(db)
    r = await ask_fee(efua, shop, 195, code=code_of(efua))
    assert r.status_code == 201
    assert (await to_do(efua))["waiting"] == []


async def test_an_admin_and_a_colleagues_approval_at_once(efua, esi, abena, shop, db):
    asked = (await ask_fee(abena, shop)).json()["fee_request"]["id"]
    replies = await asyncio.gather(
        approve(esi, asked), ask_fee(efua, shop, 100, code=code_of(efua))
    )
    assert replies[1].status_code == 201
    assert replies[0].status_code in (200, 409)
    assert (await now(db))[0] == 100


async def test_everyone_else_still_asks(abena, kojo, shop, db):
    """A code doesn't change that"""
    await pause(kojo, shop)
    r = await ask_fee(abena, shop, code=code_of(abena))
    assert r.status_code == 201 and r.json()["fee_request"]
    r = await limits(kojo, shop, *RAISED, code=code_of(kojo))
    assert r.json()["limits_request"]
    r = await ask(kojo, shop, code=code_of(kojo))
    assert r.json()["request"] and r.json()["pause"]
    assert await now(db) == (195, *USUAL)


# Payouts above the second border


@pytest.fixture
async def large(ama, shop, outbox, db, monkeypatch) -> str:
    monkeypatch.setattr(settings, "CHECK_PAYOUTS_ABOVE", 100_00)
    monkeypatch.setattr(settings, "TWO_CHECKS_ABOVE", 300_00)
    await add(ama, shop, outbox)
    return await start(ama, shop, db, 400_00)


async def test_a_very_large_payout(efua, abena, ama, shop, large):
    assert (await look(abena, large))["checks_needed"] == 2
    assert (await look(efua, large))["checks_needed"] == 1
    r = await approve_payout(efua, large)
    assert r.status_code == 200 and r.json()["message"] == "Sent"
    assert (await payouts(ama, shop))[0]["status"] == "sending"


async def test_one_they_approved_before_they_were_an_admin(
    efua, abena, ama, shop, large, db
):
    r = await approve_payout(abena, large)
    assert r.json()["message"] == "It waits for a colleague"
    assert (await look(abena, large))["approved_by_me"]
    assert (await change_role(efua, "abena", "admin")).status_code == 200
    assert not (await look(abena, large))["approved_by_me"]
    await forget_last_code(db)
    r = await approve_payout(abena, large)
    assert r.status_code == 200 and r.json()["message"] == "Sent"
