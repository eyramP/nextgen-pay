"""Staff change what a shop pays and how much it can take. A new fee and higher limits
need a colleague, lower limits don't"""

import asyncio
import uuid

import pytest
from sqlmodel import col, select, update

from backend.app.auth.models import StaffRole
from backend.app.merchants.models import Merchant, MerchantMember, MerchantRole
from backend.app.payments.models import Payment
from backend.app.scripts.add_staff import add_staff
from backend.app.staff import changes
from backend.app.staff.models import Activity
from backend.tests.conftest import client
from backend.tests.test_pausing import (
    approve,
    ask,
    pause,
    refuse,
    someone,
    staff_shop,
    take_back,
    to_do,
)
from backend.tests.test_payments import pay

# A new shop of a person: 1.95%, and up to GHS 1,000 at once and GHS 5,000 in a day
USUAL = (1_000_00, 5_000_00)
WHY = "They sell a lot more now"


@pytest.fixture
async def abena(outbox):
    return await someone(outbox, "abena", StaffRole.FINANCE, "10.0.0.6")


@pytest.fixture
async def yaa(outbox):
    return await someone(outbox, "yaa", StaffRole.FINANCE, "10.0.0.7")


@pytest.fixture
async def kojo(outbox):
    return await someone(outbox, "kojo", StaffRole.COMPLIANCE, "10.0.0.8")


@pytest.fixture
async def efua(outbox):
    return await someone(outbox, "efua", StaffRole.ADMIN, "10.0.0.9")


async def ask_fee(who, shop, fee_bps=150, reason=WHY, code=None):
    return await who[0].post(
        f"{staff_shop(shop)}/fee",
        json={"fee_bps": fee_bps, "reason": reason, "code": code},
    )


async def limits(who, shop, payment, day, reason=WHY, seen=USUAL, code=None):
    return await who[0].post(
        f"{staff_shop(shop)}/limits",
        json={
            "payment_limit": payment,
            "daily_limit": day,
            "seen": {"payment_limit": seen[0], "daily_limit": seen[1]},
            "reason": reason,
            "code": code,
        },
    )


async def now(db) -> tuple[int, int, int]:
    shop = (
        await db.exec(select(Merchant).execution_options(populate_existing=True))
    ).one()
    return shop.fee_bps, shop.payment_limit, shop.daily_limit


async def log(db) -> list[tuple[str, str]]:
    lines = await db.exec(
        select(Activity.event, Activity.detail)
        .where(col(Activity.merchant_id).is_not(None), Activity.event != "shop_opened")
        .order_by(col(Activity.id))
    )
    return [tuple(line) for line in lines]


async def news(ama) -> list[dict]:
    return (await ama.get("/api/v1/notifications/all")).json()["news"]


# The fee


async def test_a_new_fee_needs_a_colleague(abena, yaa, ama, shop, db, outbox):
    r = await ask_fee(abena, shop)
    assert r.status_code == 201, r.text
    assert r.json()["fee_bps"] == 195
    asked = r.json()["fee_request"]["id"]
    assert await now(db) == (195, *USUAL)

    [change] = (await to_do(yaa))["waiting"]
    assert change["id"] == asked and change["kind"] == "fee"
    assert change["old"] == {"fee_bps": 195} and change["new"] == {"fee_bps": 150}
    assert change["reason"] == WHY
    outbox.clear()
    assert (await approve(yaa, asked)).status_code == 200
    assert await now(db) == (150, *USUAL)
    assert (await yaa[0].get(staff_shop(shop))).json()["fee_request"] is None

    [email] = outbox
    assert email.to == "ama@example.com"
    assert "1.95%" in email.body and "1.5%" in email.body
    assert WHY not in email.body
    assert await log(db) == [
        ("change_asked", f"Fee 1.95% to 1.5%. {WHY}"),
        ("change_approved", f"Fee 1.95% to 1.5%. {WHY}"),
    ]


async def test_it_counts_for_payments_started_afterwards(abena, yaa, ama, shop, db):
    first = (await pay(ama, shop, amount=100_00)).json()["id"]
    asked = (await ask_fee(abena, shop, 300)).json()["fee_request"]["id"]
    await approve(yaa, asked)
    second = (await pay(ama, shop, amount=100_00)).json()["id"]
    fees = dict(
        (await db.exec(select(Payment.id, Payment.fee))).all(),
    )
    assert fees[uuid.UUID(first)] == 1_95 and fees[uuid.UUID(second)] == 3_00


@pytest.mark.parametrize("fee", [-1, 501, 10_000, 1.5, "150", None])
async def test_a_fee_stays_within_borders(abena, shop, db, fee):
    assert (await ask_fee(abena, shop, fee)).status_code in (400, 422)
    assert await log(db) == []


@pytest.mark.parametrize("fee", [0, 500])
async def test_the_borders_themselves(abena, yaa, shop, db, fee):
    asked = (await ask_fee(abena, shop, fee)).json()["fee_request"]["id"]
    assert (await approve(yaa, asked)).status_code == 200
    assert (await now(db))[0] == fee


async def test_the_same_fee_is_no_change(abena, shop):
    assert (await ask_fee(abena, shop, 195)).status_code == 409


# The limits


async def test_higher_limits_need_a_colleague(kojo, efua, ama, shop, db, outbox):
    r = await limits(kojo, shop, 2_000_00, 9_000_00)
    assert r.status_code == 200, r.text
    asked = r.json()["limits_request"]["id"]
    assert (await pay(ama, shop, amount=1_500_00)).status_code == 422

    [change] = (await to_do(efua))["waiting"]
    assert change["kind"] == "limits"
    assert change["old"] == {"payment_limit": 1_000_00, "daily_limit": 5_000_00}
    assert change["new"] == {"payment_limit": 2_000_00, "daily_limit": 9_000_00}
    outbox.clear()
    assert (await approve(efua, asked)).status_code == 200
    assert await now(db) == (195, 2_000_00, 9_000_00)
    assert (await pay(ama, shop, amount=1_500_00)).status_code == 201
    [email] = outbox
    for amount in ("GHS 1,000.00", "GHS 2,000.00", "GHS 5,000.00", "GHS 9,000.00"):
        assert amount in email.body
    what = (
        "One payment GHS 1,000.00 to GHS 2,000.00, a day GHS 5,000.00 to GHS 9,000.00"
    )
    assert await log(db) == [
        ("change_asked", f"{what}. {WHY}"),
        ("change_approved", f"{what}. {WHY}"),
    ]


@pytest.mark.parametrize("new", [(2_000_00, 4_000_00), (500_00, 6_000_00)])
async def test_one_up_and_one_down_needs_a_colleague(kojo, shop, db, new):
    r = await limits(kojo, shop, *new)
    assert r.json()["limits_request"] and await now(db) == (195, *USUAL)


async def test_lower_limits_work_at_once(kojo, ama, shop, db, outbox):
    outbox.clear()
    r = await limits(kojo, shop, 500_00, 5_000_00, "Many complaints")
    assert r.status_code == 200, r.text
    assert r.json()["limits_request"] is None and r.json()["payment_limit"] == 500_00
    assert await now(db) == (195, 500_00, 5_000_00)
    assert (await pay(ama, shop, amount=600_00)).status_code == 422
    [email] = outbox
    assert "GHS 500.00" in email.body and "complaints" not in email.body
    # Only what changed
    assert "GHS 5,000.00" not in email.body
    assert await log(db) == [
        ("limits_lowered", "One payment GHS 1,000.00 to GHS 500.00. Many complaints")
    ]


@pytest.mark.parametrize(
    "new",
    [(6_000_00, 5_999_99), (0, 5_000_00), (99, 5_000_00), (-1, 1), (1_000_00, 10**12)],
)
async def test_limits_stay_within_borders(kojo, shop, db, new):
    assert (await limits(kojo, shop, *new)).status_code in (400, 422)
    assert await now(db) == (195, *USUAL) and await log(db) == []


async def test_the_same_limits_are_no_change(kojo, shop):
    assert (await limits(kojo, shop, *USUAL)).status_code == 409


async def test_limits_that_changed_after_the_page_was_opened(kojo, efua, shop, db):
    """What looked like a rise could be a cut by now, which nobody would check"""
    await limits(efua, shop, 100_00, 200_00)
    assert (await limits(kojo, shop, 50_00, 5_000_00)).status_code == 409
    assert await now(db) == (195, 100_00, 200_00)


async def test_a_cut_ends_a_request_to_raise(kojo, efua, shop, db):
    asked = (await limits(kojo, shop, 2_000_00, 9_000_00)).json()["limits_request"]
    r = await limits(efua, shop, 500_00, 1_000_00)
    assert r.json()["limits_request"] is None
    assert (await approve(efua, asked["id"])).status_code == 409
    assert (await to_do(kojo))["mine"][0]["status"] == "ended"
    assert await now(db) == (195, 500_00, 1_000_00)
    r = await limits(kojo, shop, 600_00, 1_000_00, seen=(500_00, 1_000_00))
    assert r.status_code == 200 and r.json()["limits_request"]


# Asking and answering


async def test_one_open_request_of_each_kind(outbox, kojo, efua, abena, yaa, shop):
    adwoa = await someone(outbox, "adwoa", StaffRole.COMPLIANCE, "10.0.1.2")
    await pause(kojo, shop)
    assert (await ask(kojo, shop)).status_code == 201
    assert (await ask_fee(abena, shop)).status_code == 201
    assert (await limits(kojo, shop, 2_000_00, 9_000_00)).status_code == 200
    assert (await ask_fee(yaa, shop, 100)).status_code == 409
    assert (await limits(adwoa, shop, 3_000_00, 9_000_00)).status_code == 409
    opened = (await efua[0].get(staff_shop(shop))).json()
    kinds = [opened[k]["kind"] for k in ("request", "fee_request", "limits_request")]
    assert kinds == ["continue", "fee", "limits"]
    assert {w["kind"] for w in (await to_do(efua))["waiting"]} == set(kinds)
    assert [w["kind"] for w in (await to_do(abena))["waiting"]] == []


async def test_nobody_approves_their_own(abena, kojo, shop, db):
    fee = (await ask_fee(abena, shop)).json()["fee_request"]["id"]
    raise_ = (await limits(kojo, shop, *[2_000_00] * 2)).json()["limits_request"]["id"]
    for who, change in ((abena, fee), (kojo, raise_)):
        assert (await approve(who, change)).status_code == 409
        assert (await take_back(who, change)).status_code == 200
    assert await now(db) == (195, *USUAL)
    assert ("change_taken_back", "Fee 1.95% to 1.5%") in await log(db)


async def test_refusing_changes_nothing(abena, yaa, shop, db, outbox):
    asked = (await ask_fee(abena, shop)).json()["fee_request"]["id"]
    outbox.clear()
    assert (await refuse(yaa, asked, "Too low")).status_code == 200
    assert await now(db) == (195, *USUAL) and not outbox
    assert (await log(db))[-1] == ("change_refused", "Fee 1.95% to 1.5%. Too low")
    assert (await to_do(abena))["mine"][0]["answer"] == "Too low"


async def test_two_approvals_at_once(abena, yaa, efua, ama, shop, db, outbox):
    asked = (await ask_fee(abena, shop)).json()["fee_request"]["id"]
    outbox.clear()
    replies = await asyncio.gather(approve(yaa, asked), approve(efua, asked))
    assert sorted(r.status_code for r in replies) == [200, 409]
    assert len(outbox) == 1 and (await now(db))[0] == 150


async def test_an_approval_and_a_cut_at_once(kojo, efua, shop, db):
    """Whichever comes second no longer fits what the shop has"""
    asked = (await limits(kojo, shop, 2_000_00, 9_000_00)).json()["limits_request"]
    replies = await asyncio.gather(
        approve(efua, asked["id"]), limits(kojo, shop, 500_00, 1_000_00)
    )
    assert sorted(r.status_code for r in replies) == [200, 409]
    raised = replies[0].status_code == 200
    assert (await now(db))[1:] == (
        (2_000_00, 9_000_00) if raised else (500_00, 1_000_00)
    )


async def test_a_request_is_too_old_after_7_days(abena, yaa, shop, db, monkeypatch):
    asked = (await ask_fee(abena, shop)).json()["fee_request"]["id"]
    monkeypatch.setattr(changes, "LASTS", changes.LASTS * 0)
    assert (await approve(yaa, asked)).status_code == 409
    assert await now(db) == (195, *USUAL)


async def test_each_kind_ends_with_its_own_role(efua, abena, kojo, shop, db):
    """Someone who moves from compliance to finance no longer asks for limits"""
    raise_ = (await limits(kojo, shop, 2_000_00, 9_000_00)).json()["limits_request"]
    await add_staff("kojo@example.com", StaffRole.FINANCE, "Kojo", "Owusu")
    fee = (await ask_fee(kojo, shop)).json()["fee_request"]["id"]
    await add_staff("kojo@example.com", StaffRole.ADMIN, "Kojo", "Owusu")
    assert (await approve(efua, raise_["id"])).status_code == 409
    assert (await approve(abena, fee)).status_code == 200


# Who may do what


async def test_who_may_change_what(outbox, abena, kojo, yaa, shop, db):
    adwoa = await someone(outbox, "adwoa", StaffRole.COMPLIANCE, "10.0.1.2")
    yaw = await someone(outbox, "yaw", StaffRole.SUPPORT, "10.0.1.1")
    fee = (await ask_fee(yaa, shop)).json()["fee_request"]["id"]
    raise_ = (await limits(adwoa, shop, 2_000_00, 9_000_00)).json()["limits_request"]
    before = await log(db)
    for who, change in (
        (yaw, fee),
        (kojo, fee),
        (yaw, raise_["id"]),
        (abena, raise_["id"]),
    ):
        assert (await approve(who, change)).status_code == 403
        assert (await refuse(who, change)).status_code == 403
    for who in (yaw, kojo):
        assert (await ask_fee(who, shop)).status_code == 403
    for who in (yaw, abena):
        assert (await limits(who, shop, 500_00, 500_00)).status_code == 403
    assert [w["kind"] for w in (await to_do(kojo))["waiting"]] == ["limits"]
    assert [w["kind"] for w in (await to_do(abena))["waiting"]] == ["fee"]
    assert (await to_do(yaw))["waiting"] == []
    assert await log(db) == before


async def test_for_shops_none_of_it_exists(ama, shop):
    for who, status in (((ama, None), 404), ((client(), None), 401)):
        assert (await ask_fee(who, shop)).status_code == status
        assert (await limits(who, shop, 9_000_00, 9_000_00)).status_code == status


async def test_a_shop_that_does_not_exist(efua):
    nowhere = f"/x/{uuid.uuid4()}"
    assert (await ask_fee(efua, nowhere)).status_code == 404
    assert (await limits(efua, nowhere, 1_00, 1_00)).status_code == 404


@pytest.mark.parametrize("reason", ["", "  ", "x" * 501])
async def test_a_reason_is_needed(efua, shop, reason):
    assert (await ask_fee(efua, shop, reason=reason)).status_code == 422
    assert (await limits(efua, shop, 50_00, 50_00, reason)).status_code == 422


async def test_the_log_hides_private_parts_but_not_amounts(kojo, efua, shop, db):
    await limits(
        kojo, shop, 1_000_00, 4_000_000_00, "Call 024 412 3456 " + "a@b " * 100
    )
    [(_, detail)] = await log(db)
    assert "GHS 5,000.00 to GHS 4,000,000.00" in detail and "••• 3456" in detail


# What the shop hears


async def test_the_owner_hears_it_in_the_app(kojo, abena, yaa, ama, shop, db):
    await limits(kojo, shop, 500_00, 5_000_00, "Zebra")
    asked = (await ask_fee(abena, shop, reason="Zebra")).json()["fee_request"]["id"]
    await approve(yaa, asked)
    items = await news(ama)
    assert [i["title"] for i in items] == [
        "Your fee has changed",
        "Your limits have changed",
    ]
    assert "Zebra" not in str(items)
    kinds = (await ama.get(f"{shop}/notifications")).json()["kinds"]
    assert [k["always_on"] for k in kinds if k["kind"] == "terms_changed"] == [True]
    await db.exec(update(MerchantMember).values(role=MerchantRole.CASHIER))
    await db.commit()
    assert await news(ama) == []


async def test_an_email_that_cannot_be_sent_changes_nothing(
    kojo, shop, db, monkeypatch
):
    from backend.app.core.emails import messages

    def broken(*args, **kwargs):
        raise RuntimeError

    monkeypatch.setattr(messages, "send_terms_changed_email", broken)
    assert (await limits(kojo, shop, 500_00, 500_00)).status_code == 200
    assert await now(db) == (195, 500_00, 500_00)
