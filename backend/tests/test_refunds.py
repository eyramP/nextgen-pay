"""Money goes back to the wallet or card it came from, and never more than was paid"""

import asyncio
import uuid
from datetime import timedelta
from unittest.mock import patch

import pytest
from loguru import logger
from sqlmodel import col, select, update

from backend.app.auth.models import utc_now
from backend.app.core.config import Settings, settings
from backend.app.ledger import service as ledger
from backend.app.ledger.models import AccountKind
from backend.app.merchants.models import Merchant, MerchantMember, MerchantRole
from backend.app.merchants.service import new_merchant
from backend.app.payments import refunds, service
from backend.app.payments.models import Payment, Refund, RefundFailure, RefundStatus
from backend.app.payments.providers import (
    Card,
    ChargeResult,
    ChargeStatus,
    ProviderUnavailable,
    RefundResult,
    RefundState,
)
from backend.app.payments.simulator import Simulator, SimulatorRefund
from backend.app.payments.tasks import run_one_round
from backend.app.payouts import payday
from backend.app.scripts.show_ledger import show_ledger
from backend.tests.conftest import client
from backend.tests.test_payments import balance, later, pay
from backend.tests.test_payout_account import add, set_role
from backend.tests.test_payouts import (
    MONDAY,
    SEVEN,
    after,
    at,
    next_payout,
    pay_if_due,
    payouts,
    sell,
    share,
)

DAY = timedelta(days=1)


async def refund(who, shop, payment, amount, key=None):
    return await who.post(
        f"{shop}/payments/{payment}/refunds",
        json={"amount": amount},
        headers={"Idempotency-Key": key or uuid.uuid4().hex},
    )


async def details(who, shop, payment) -> dict:
    r = await who.get(f"{shop}/payments/{payment}/refunds")
    assert r.status_code == 200, r.text
    return r.json()


async def shown(who, shop, payment) -> dict:
    return (await who.get(f"{shop}/payments/{payment}")).json()


async def receipt(payment) -> dict:
    return (await client().get(f"/api/v1/receipts/{payment}")).json()


async def settle(db, seconds: int = 10) -> None:
    """Pretend time has passed, then run the regular check"""
    past = timedelta(seconds=seconds)
    await db.exec(
        update(Refund).values(
            next_check_at=Refund.next_check_at - past - timedelta(seconds=10),
            created_at=Refund.created_at - past,
            completed_at=Refund.completed_at - past,
        )
    )
    await db.exec(
        update(SimulatorRefund).values(answered_at=SimulatorRefund.answered_at - past)
    )
    await db.commit()
    await run_one_round()


async def in_transit(db) -> int:
    db.expire_all()
    totals = await ledger.totals(db)
    assert sum(totals.values()) == 0
    return -totals.get(AccountKind.IN_TRANSIT, 0)


@pytest.fixture
async def sale(ama, shop, db) -> str:
    return await sell(ama, shop, db, when=utc_now())


async def test_a_full_refund(ama, shop, sale, db):
    # Another sale pays for our fee, which is not returned
    await sell(ama, shop, db, when=utc_now())
    before = await balance(ama, shop)
    assert await details(ama, shop, sale) == {"refunds": [], "refundable": 100_00}

    r = await refund(ama, shop, sale, 100_00)
    assert r.status_code == 201, r.text
    made = r.json()
    assert (made["amount"], made["status"]) == (100_00, "sending")
    assert made["made_by"] == "Ama Mensah"
    assert made["simulated"] is True
    assert await balance(ama, shop) == before - 100_00
    assert await in_transit(db) == 100_00
    # Not yet a refund for the customer
    assert (await receipt(sale))["refunds"] == []

    await settle(db)
    page = await details(ama, shop, sale)
    assert page["refundable"] == 0
    [done] = page["refunds"]
    assert (done["id"], done["status"]) == (made["id"], "refunded")
    assert done["completed_at"]
    assert await balance(ama, shop) == before - 100_00
    assert await in_transit(db) == 0
    assert await show_ledger()

    # The payment stays paid, and its fee stays with us
    payment = await shown(ama, shop, sale)
    assert (payment["status"], payment["amount"]) == ("paid", 100_00)
    assert (payment["fee"], payment["refunded"]) == (100_00 - share(100_00), 100_00)
    # The customer sees the amount and the date, and nothing else
    assert (await receipt(sale))["refunds"] == [
        {"amount": 100_00, "completed_at": done["completed_at"]}
    ]


async def test_in_parts(ama, shop, sale, db):
    await sell(ama, shop, db, when=utc_now())
    assert (await refund(ama, shop, sale, 60_00)).status_code == 201
    r = await refund(ama, shop, sale, 40_01)
    assert r.status_code == 422
    assert "GHS 40.00" in r.json()["detail"]["message"]
    assert (await refund(ama, shop, sale, 39_50)).status_code == 201
    # Half a cedi is left, so that is the least
    assert (await refund(ama, shop, sale, 49)).status_code == 422
    assert (await refund(ama, shop, sale, 50)).status_code == 201
    r = await refund(ama, shop, sale, 50)
    assert r.status_code == 409
    page = await details(ama, shop, sale)
    # Newest first
    assert [x["amount"] for x in page["refunds"]] == [50, 39_50, 60_00]
    assert (await shown(ama, shop, sale))["refunded"] == 100_00


@pytest.mark.parametrize("amount", [0, -1, 99, 100_01, 1.5, "100", None, 10**30])
async def test_amounts_that_are_refused(ama, shop, sale, amount):
    assert (await refund(ama, shop, sale, amount)).status_code == 422
    assert (await shown(ama, shop, sale))["refunded"] == 0


async def test_ninety_days(ama, shop, sale, db):
    async def paid(ago):
        await db.exec(update(Payment).values(completed_at=utc_now() - ago))
        await db.commit()

    await paid(90 * DAY)
    assert (await details(ama, shop, sale))["refundable"] == 0
    r = await refund(ama, shop, sale, 10_00)
    assert r.status_code == 409
    assert "90 days" in r.json()["detail"]["message"]
    await paid(90 * DAY - timedelta(minutes=1))
    assert (await details(ama, shop, sale))["refundable"] == 100_00
    assert (await refund(ama, shop, sale, 10_00)).status_code == 201


@pytest.mark.parametrize("phone", ["024 412 0001", "024 412 0003"])
async def test_only_paid_payments(ama, shop, db, phone):
    id = (await pay(ama, shop, phone=phone)).json()["id"]
    await later(db, 10)  # one was declined and one still waits
    assert (await details(ama, shop, id))["refundable"] == 0
    assert (await refund(ama, shop, id, 10_00)).status_code == 409


async def test_the_balance_is_too_low(ama, shop, sale, db):
    r = await refund(ama, shop, sale, share(100_00) + 1)
    assert r.status_code == 409
    assert "balance" in r.json()["detail"]["message"]
    assert "GHS 98.05" in r.json()["detail"]["action"]
    assert (await details(ama, shop, sale))["refunds"] == []
    assert (await refund(ama, shop, sale, share(100_00))).status_code == 201
    assert await balance(ama, shop) == 0


async def test_money_in_a_payout_cannot_be_used(ama, shop, outbox, db):
    await add(ama, shop, outbox)
    id = await sell(ama, shop, db)
    assert await pay_if_due(SEVEN) == 1
    with patch.object(refunds, "utc_now", lambda: SEVEN):
        assert (await refund(ama, shop, id, 1_00)).status_code == 409
    assert await balance(ama, shop) == 0


async def test_repeating_and_tapping_twice(ama, shop, sale, db):
    key = uuid.uuid4().hex
    replies = await asyncio.gather(
        *(refund(ama, shop, sale, 30_00, key) for _ in range(5))
    )
    assert {r.status_code for r in replies} == {201}
    assert len({r.json()["id"] for r in replies}) == 1
    assert (await shown(ama, shop, sale))["refunded"] == 30_00
    # The same key for something else is a mistake
    assert (await refund(ama, shop, sale, 31_00, key)).status_code == 409
    other = await sell(ama, shop, db, when=utc_now())
    assert (await refund(ama, shop, other, 30_00, key)).status_code == 409


async def test_many_at_once_never_refund_too_much(ama, shop, sale, db):
    await sell(ama, shop, db, 500_00, when=utc_now())
    replies = await asyncio.gather(*(refund(ama, shop, sale, 30_00) for _ in range(8)))
    assert sorted(r.status_code for r in replies) == [201] * 3 + [422] * 5
    assert (await shown(ama, shop, sale))["refunded"] == 90_00


async def test_never_below_zero_also_while_a_payout_starts(ama, shop, outbox, db):
    await add(ama, shop, outbox)
    ids = [await sell(ama, shop, db) for _ in range(4)]
    with patch.object(refunds, "utc_now", lambda: SEVEN):
        replies = await asyncio.gather(
            *(refund(ama, shop, id, 98_00) for id in ids),
            pay_if_due(SEVEN),
            *(refund(ama, shop, id, 2_00) for id in ids),
        )
    left = await balance(ama, shop)
    assert left >= 0
    refunded = sum(
        r.json()["amount"] for r in replies if not isinstance(r, int) and r.is_success
    )
    paid_out = sum(p["amount"] for p in await payouts(ama, shop))
    assert left + refunded + paid_out == 4 * share(100_00)
    assert await in_transit(db) == refunded + paid_out


@pytest.mark.parametrize(
    "pesewas,reason", [(91, RefundFailure.ACCOUNT), (92, RefundFailure.PROVIDER)]
)
async def test_a_refund_that_fails(ama, shop, sale, db, pesewas, reason):
    await refund(ama, shop, sale, 50_00 + pesewas)
    assert (await shown(ama, shop, sale))["refunded"] == 50_00 + pesewas
    await settle(db)
    page = await details(ama, shop, sale)
    [failed] = page["refunds"]
    assert (failed["status"], failed["failure_reason"]) == ("failed", reason.value)
    # The money is back, and can be refunded again
    assert await balance(ama, shop) == share(100_00)
    assert (await shown(ama, shop, sale))["refunded"] == 0
    assert page["refundable"] == 100_00
    assert (await receipt(sale))["refunds"] == []
    assert await in_transit(db) == 0
    assert (await refund(ama, shop, sale, 60_00)).status_code == 201


async def test_a_lost_answer_is_checked_again(ama, shop, sale, db):
    r = await refund(ama, shop, sale, 50_95)
    assert r.status_code == 201
    assert r.json()["status"] == "sending"
    await settle(db)
    [done] = (await details(ama, shop, sale))["refunds"]
    assert done["status"] == "refunded"
    asked = (await db.exec(select(SimulatorRefund))).one()
    assert (str(asked.reference), asked.amount) == (done["id"], 50_95)


async def test_a_refund_that_never_arrived(ama, shop, sale, db):
    await refund(ama, shop, sale, 50_96)
    await settle(db, 50)
    [one] = (await details(ama, shop, sale))["refunds"]
    assert one["status"] == "sending"
    await settle(db, 20)
    [one] = (await details(ama, shop, sale))["refunds"]
    assert (one["status"], one["failure_reason"]) == ("failed", "not_sent")
    assert await balance(ama, shop) == share(100_00)


async def test_no_clear_answer_stays_on_its_way(ama, shop, sale, db):
    await refund(ama, shop, sale, 50_97)
    await settle(db, 3 * 24 * 3600)
    [one] = (await details(ama, shop, sale))["refunds"]
    assert one["status"] == "sending"
    assert await in_transit(db) == 50_97


async def test_an_error_after_it_was_saved(ama, shop, sale, db, monkeypatch):
    async def broken(*args):
        raise RuntimeError("bug")

    monkeypatch.setattr(Simulator, "refund", broken)
    r = await refund(ama, shop, sale, 10_00)
    # An error here would invite a second one
    assert (r.status_code, r.json()["status"]) == (201, "sending")


@pytest.mark.parametrize("first", [RefundState.REFUNDED, RefundState.FAILED])
async def test_a_changed_answer_moves_nothing(ama, shop, sale, db, first):
    id = uuid.UUID((await refund(ama, shop, sale, 10_00)).json()["id"])
    yes = RefundResult(RefundState.REFUNDED, amount=10_00)
    no = RefundResult(RefundState.FAILED, reason=RefundFailure.PROVIDER)
    answers = [yes, no] if first == RefundState.REFUNDED else [no, yes]
    lines: list[str] = []
    sink = logger.add(lambda line: lines.append(str(line)), level="ERROR")
    try:
        await asyncio.gather(*(refunds.apply_result(id, answers[0]) for _ in range(4)))
        settled = await balance(ama, shop)
        assert not lines
        await refunds.apply_result(id, answers[1])
    finally:
        logger.remove(sink)
    assert len(lines) == 1 and str(id) in lines[0]
    assert await balance(ama, shop) == settled
    assert await in_transit(db) == 0


async def test_another_amount_is_for_a_person(ama, shop, sale, db):
    id = uuid.UUID((await refund(ama, shop, sale, 10_00)).json()["id"])
    await refunds.apply_result(id, RefundResult(RefundState.REFUNDED, amount=9_00))
    assert (await db.get(Refund, id)).status == RefundStatus.SENDING


async def test_a_slow_provider(ama, shop, sale, db, monkeypatch):
    async def down(self, reference):
        raise ProviderUnavailable("down")

    await refund(ama, shop, sale, 10_00)
    monkeypatch.setattr(Simulator, "check_refund", down)
    await settle(db, 3600)
    assert (await db.exec(select(Refund.status))).one() == RefundStatus.SENDING


async def test_a_card(ama, shop, db):
    r = await ama.post(
        f"{shop}/payments",
        json={"amount": 100_00, "channel": "card"},
        headers={"Idempotency-Key": uuid.uuid4().hex},
    )
    id = r.json()["id"]
    paid = ChargeResult(ChargeStatus.PAID, 100_00, card=Card("visa", "4242"))
    await service.apply_result(uuid.UUID(id), paid, db)
    assert (await refund(ama, shop, id, 20_00)).status_code == 201
    await settle(db)
    assert (await receipt(id))["refunds"][0]["amount"] == 20_00


# Holds


@pytest.fixture
def hold(monkeypatch):
    default = Settings.model_fields["HOLD_PERCENT"].default
    monkeypatch.setattr(settings, "HOLD_PERCENT", default)


async def sell_held(who, shop, db, amount=100_00) -> str:
    """Paid on Sunday, and held until the next one"""
    id = await sell(who, shop, db, amount)
    held_until = at(after(MONDAY, 6), 18)
    await db.exec(
        update(Payment)
        .where(col(Payment.id) == uuid.UUID(id))
        .values(held_until=held_until)
    )
    await db.commit()
    return id


@pytest.mark.parametrize("amount,left", [(50_00, 4_90), (25_00, 7_35), (100_00, 0)])
async def test_a_refund_lowers_the_hold(
    ama, shop, outbox, db, hold, monkeypatch, amount, left
):
    await add(ama, shop, outbox)
    first = await sell_held(ama, shop, db)
    await sell_held(ama, shop, db, 200_00)
    held = 9_80 + 19_61
    page = await next_payout(ama, shop, monkeypatch, at(MONDAY, 1))
    monkeypatch.undo()
    assert page["hold"]["amount"] == held

    with patch.object(refunds, "utc_now", lambda: at(MONDAY, 1)):
        assert (await refund(ama, shop, first, amount)).status_code == 201
    page = await next_payout(ama, shop, monkeypatch, at(MONDAY, 1))
    monkeypatch.undo()
    assert page["hold"]["amount"] == 19_61 + left
    money = share(100_00) + share(200_00) - amount
    assert page["amount"] == money - 19_61 - left
    assert await pay_if_due(SEVEN) == 1
    [payout] = await payouts(ama, shop)
    assert payout["amount"] == page["amount"]
    assert payout["held_back"] == 19_61 + left
    assert await balance(ama, shop) == 19_61 + left


async def test_a_failed_refund_brings_the_hold_back(
    ama, shop, outbox, db, hold, monkeypatch
):
    await add(ama, shop, outbox)
    id = await sell_held(ama, shop, db)
    with patch.object(refunds, "utc_now", lambda: at(MONDAY, 1)):
        await refund(ama, shop, id, 50_91)
        await refunds.apply_result(
            (await db.exec(select(Refund.id))).one(),
            RefundResult(RefundState.FAILED, reason=RefundFailure.ACCOUNT),
        )
    page = await next_payout(ama, shop, monkeypatch, at(MONDAY, 1))
    assert page["hold"]["amount"] == 9_80


async def test_held_money_can_be_refunded(ama, shop, outbox, db, hold, monkeypatch):
    await add(ama, shop, outbox)
    id = await sell_held(ama, shop, db)
    assert await pay_if_due(SEVEN) == 1
    assert await balance(ama, shop) == 9_80
    with patch.object(refunds, "utc_now", lambda: SEVEN):
        assert (await refund(ama, shop, id, 9_81)).status_code == 409
        assert (await refund(ama, shop, id, 9_80)).status_code == 201
    # Nothing is left, so nothing is held or waiting either
    page = await next_payout(ama, shop, monkeypatch, at(MONDAY, 12))
    assert (page["amount"], page["hold"]["amount"], page["hold"]["releases"]) == (
        0,
        0,
        [],
    )


async def test_which_release_gets_smaller(ama, shop, outbox, db, hold, monkeypatch):
    """The first one, because what is held longer stays held"""
    await add(ama, shop, outbox)
    first = await sell_held(ama, shop, db)
    second = await sell_held(ama, shop, db)
    await db.exec(
        update(Payment)
        .where(col(Payment.id) == uuid.UUID(second))
        .values(held_until=Payment.held_until + DAY)
    )
    await db.commit()
    assert await pay_if_due(SEVEN) == 1
    with patch.object(refunds, "utc_now", lambda: SEVEN):
        assert (await refund(ama, shop, first, 5_00)).status_code == 201
    page = await next_payout(ama, shop, monkeypatch, at(MONDAY, 12))
    left = 2 * 9_80 - 5_00
    assert page["hold"]["amount"] == left
    assert page["hold"]["releases"] == [
        {"day": "2027-01-18", "amount": left - 9_80},
        {"day": "2027-01-19", "amount": 9_80},
    ]


async def test_a_hold_that_was_partly_refunded_is_released(ama, shop, outbox, db, hold):
    await add(ama, shop, outbox)
    id = await sell_held(ama, shop, db)
    await sell_held(ama, shop, db, 200_00)
    await pay_if_due(SEVEN)
    with patch.object(refunds, "utc_now", lambda: SEVEN):
        assert (await refund(ama, shop, id, 10_00)).status_code == 201
    assert await pay_if_due(SEVEN + 7 * DAY) == 1
    payout = (await payouts(ama, shop))[0]
    # Also what the refund freed
    assert payout["released"] == 9_80 + 19_61
    assert payout["amount"] == 9_80 + 19_61 - 10_00
    assert payout["amount"] == payout["released"] - payout["refunds"]
    assert await balance(ama, shop) == 0


async def test_a_refund_of_todays_sale_leaves_the_payout_alone(ama, shop, outbox, db):
    """What was paid after midnight waits, so what is refunded from it does too"""
    await add(ama, shop, outbox)
    await sell(ama, shop, db)
    today = await sell(ama, shop, db, when=at(MONDAY, 5))
    with patch.object(refunds, "utc_now", lambda: at(MONDAY, 6)):
        assert (await refund(ama, shop, today, 60_00)).status_code == 201
    await pay_if_due(SEVEN)
    [payout] = await payouts(ama, shop)
    assert payout["amount"] == share(100_00)
    assert await balance(ama, shop) == share(100_00) - 60_00


async def test_a_full_refund_of_todays_sale(ama, shop, outbox, db):
    """Our fee comes from the rest, and the balance ends at zero, not below"""
    await add(ama, shop, outbox)
    await sell(ama, shop, db)
    today = await sell(ama, shop, db, when=at(MONDAY, 5))
    with patch.object(refunds, "utc_now", lambda: at(MONDAY, 6)):
        assert (await refund(ama, shop, today, 100_00)).status_code == 201
    await pay_if_due(SEVEN)
    [payout] = await payouts(ama, shop)
    assert payout["amount"] == 2 * share(100_00) - 100_00
    assert await balance(ama, shop) == 0


# What stays the same


async def test_the_daily_limit_and_sales_stay(ama, shop, sale):
    before = (await ama.get(f"{shop}/home")).json()
    await refund(ama, shop, sale, 98_00)
    after_it = (await ama.get(f"{shop}/home")).json()
    assert (after_it["total"], after_it["count"]) == (before["total"], 1)
    assert after_it["days"] == before["days"]


async def test_a_refund_does_not_make_room_in_the_daily_limit(ama, shop, sale, db):
    await refund(ama, shop, sale, 98_00)
    await db.exec(update(Merchant).values(payment_limit=100_00, daily_limit=150_00))
    await db.commit()
    assert (await pay(ama, shop, 60_00)).status_code == 422
    assert (await pay(ama, shop, 50_00)).status_code == 201


async def test_a_refunded_request_stays_closed(ama, shop, db):
    asked = (await ama.post(f"{shop}/requests", json={"amount": 100_00})).json()
    link = f"/api/v1/requests/{asked['code']}"
    payer = {"channel": "mtn", "customer_phone": "0244120000"}

    async def pay_it():
        return await client().post(
            f"{link}/payments",
            json=payer,
            headers={"Idempotency-Key": uuid.uuid4().hex},
        )

    id = (await pay_it()).json()["id"]
    await later(db, 10)
    assert (await refund(ama, shop, id, 98_00)).status_code == 201
    await settle(db)
    assert (await client().get(link)).json()["status"] == "paid"
    assert (await pay_it()).status_code == 409


# Who may do what


@pytest.mark.parametrize(
    "role,status", [("admin", 201), ("developer", 403), ("cashier", 403)]
)
async def test_other_roles(ama, shop, sale, db, role, status):
    await refund(ama, shop, sale, 10_00)
    await set_role(db, MerchantRole(role))
    assert (await refund(ama, shop, sale, 10_00)).status_code == status
    page = await details(ama, shop, sale)
    assert page["refunds"][0]["made_by"] == "Ama Mensah"
    assert (await shown(ama, shop, sale))["refunded"] >= 10_00


async def test_another_shop(ama, shop, sale, db):
    other = new_merchant("Kofi's Shop")
    db.add(other)
    await db.commit()
    theirs = f"/api/v1/merchants/{other.id}"
    for _ in range(2):
        assert (await refund(ama, theirs, sale, 10_00)).status_code == 404
        r = await ama.get(f"{theirs}/payments/{sale}/refunds")
        assert r.status_code == 404
        # Again when that shop is also mine
        me = (await db.exec(select(MerchantMember.user_id).limit(1))).one()
        if _ == 0:
            db.add(
                MerchantMember(
                    user_id=me, merchant_id=other.id, role=MerchantRole.OWNER
                )
            )
            await db.commit()
    assert (await refund(client(), shop, sale, 10_00)).status_code == 401
    assert (await refund(ama, shop, uuid.uuid4(), 10_00)).status_code == 404


async def test_the_receipt_has_nothing_private(ama, shop, sale, db):
    await refund(ama, shop, sale, 10_00)
    await refund(ama, shop, sale, 10_91)
    await settle(db)
    found = await receipt(sale)
    assert [set(r) for r in found["refunds"]] == [{"amount", "completed_at"}]
    assert not {"refunded", "fee", "refundable"} & set(found)


async def test_nothing_in_production(ama, shop, sale, monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    assert (await refund(ama, shop, sale, 10_00)).status_code == 503


async def test_make_payday_after_a_refund(ama, shop, outbox, db, sale):
    await add(ama, shop, outbox)
    await refund(ama, shop, sale, 98_00)
    # Five pesewas are left, which is less than a payout can be
    assert await payday.pay_now() == []
    assert await balance(ama, shop) == 5
