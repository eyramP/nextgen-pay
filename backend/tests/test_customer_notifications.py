"""A customer hears about one payment, without an account. Nothing here contacts Google"""

import uuid
from datetime import timedelta

import pytest
from loguru import logger
from sqlmodel import select, update

from backend.app.auth.models import utc_now
from backend.app.core.config import settings
from backend.app.notifications import service
from backend.app.notifications.models import Follower
from backend.app.payments import refunds
from backend.app.payments import service as payments
from backend.app.payments.models import Payment, Refund, RefundFailure
from backend.app.payments.providers import (
    ChargeResult,
    ChargeStatus,
    RefundResult,
    RefundState,
)
from backend.tests.conftest import client
from backend.tests.test_notifications import sale, turn_on
from backend.tests.test_payments import later, pay
from backend.tests.test_refunds import refund

PHONE = "customer-phone"
DAY = timedelta(days=1)


def path(payment) -> str:
    return f"/api/v1/receipts/{payment}/followers"


async def follow(payment, device=PHONE):
    return await client().post(path(payment), json={"installation_id": device})


async def unfollow(payment, device=PHONE):
    return await client().post(
        f"{path(payment)}/forget", json={"installation_id": device}
    )


async def followers(db) -> list[tuple[str, str]]:
    db.expire_all()
    rows = (await db.exec(select(Follower))).all()
    return [(str(f.payment_id), f.installation_id) for f in rows]


async def started(ama, shop, **more) -> str:
    """A payment that waits, and a customer who wants to hear about it"""
    id = (await pay(ama, shop, 50_00, **more)).json()["id"]
    assert (await follow(id)).status_code == 200
    return id


async def can_change(payment) -> bool:
    r = await client().get(f"/api/v1/receipts/{payment}")
    return r.json()["can_change"]


async def test_hears_that_it_is_paid(ama, shop, db, pushed, queue):
    id = await started(ama, shop)
    await later(db, 10)
    paid = ChargeResult(ChargeStatus.PAID, amount=50_00)
    for _ in range(3):
        await payments.apply_result(uuid.UUID(id), paid, db)
    await pushed.settle(queue)
    [(to, message)] = pushed
    assert to == PHONE
    assert message.title == "You paid GHS 50.00"
    assert message.path == f"/receipt/{id}"
    assert "Simulated" in message.body


async def test_hears_that_it_is_not_paid(ama, shop, db, pushed, queue):
    id = await started(ama, shop, phone="0244120001")
    await later(db, 10)
    failed = ChargeResult(ChargeStatus.FAILED)
    for _ in range(3):
        await payments.apply_result(uuid.UUID(id), failed, db)
    await pushed.settle(queue)
    [(_, message)] = pushed
    assert message.title == "Your payment of GHS 50.00 didn't go through"
    assert "haven't been charged" in message.body
    assert message.path == f"/receipt/{id}"


async def test_money_that_arrives_after_all(ama, shop, db, pushed, queue):
    id = await started(ama, shop, phone="0244120001")
    await later(db, 10)
    paid = ChargeResult(ChargeStatus.PAID, amount=50_00)
    await payments.apply_result(uuid.UUID(id), paid, db)
    await pushed.settle(queue)
    assert pushed.titles[-1] == "You paid GHS 50.00" and len(pushed) == 2


async def test_hears_about_each_refund_once(ama, shop, db, pushed, queue):
    id = await started(ama, shop)
    await later(db, 10)
    for amount in (10_00, 5_00):
        made = (await refund(ama, shop, id, amount)).json()["id"]
        queue.clear()
        for _ in range(3):
            await refunds.apply_result(
                uuid.UUID(made), RefundResult(RefundState.REFUNDED, amount=amount)
            )
        await pushed.settle(queue)
    assert pushed.titles == ["You got GHS 10.00 back", "You got GHS 5.00 back"]
    assert len({m.tag for _, m in pushed}) == 2
    assert {m.path for _, m in pushed} == {f"/receipt/{id}"}


async def test_a_failed_refund_is_the_shops_business(ama, shop, db, pushed, queue):
    id = await started(ama, shop)
    await later(db, 10)
    made = (await refund(ama, shop, id, 10_00)).json()["id"]
    queue.clear()
    await refunds.apply_result(
        uuid.UUID(made), RefundResult(RefundState.FAILED, reason=RefundFailure.ACCOUNT)
    )
    await pushed.settle(queue)
    assert pushed == []


async def test_only_that_payment(ama, shop, db, pushed, queue):
    await started(ama, shop)
    await pay(ama, shop, 70_00, phone="0244129999")
    await later(db, 10)
    await pushed.settle(queue)
    assert pushed.titles == ["You paid GHS 50.00"]


async def test_the_team_and_the_customer_each_hear_their_own(
    ama, shop, db, pushed, queue
):
    mine = await turn_on(ama)
    await started(ama, shop)
    await later(db, 10)
    await pushed.settle(queue)
    assert {to: m.title for to, m in pushed} == {
        mine: "GHS 50.00 received",
        PHONE: "You paid GHS 50.00",
    }


async def test_nothing_private_is_sent_or_logged(ama, shop, db, pushed, queue):
    lines: list[str] = []
    sink = logger.add(lambda line: lines.append(str(line)), level="DEBUG")
    try:
        id = uuid.UUID(await started(ama, shop))
        queue.clear()
        for event in service.CUSTOMER_EVENTS:
            for simulated in (True, False):
                service.notify(event, id, id, 5_00, simulated=simulated)
        assert PHONE not in str(queue)
        pushed.gone = {PHONE}
        await pushed.settle(queue)
    finally:
        logger.remove(sink)
    # Once it is gone, the rest is not sent
    assert len(pushed) == 1
    for news in map(service.NEWS.get, service.CUSTOMER_EVENTS):
        for private in ("Ama", "Shop", "024", "0000", "@", "•", "{to}"):
            assert private not in news.title + news.body
    assert PHONE not in "".join(lines)
    assert await followers(db) == []


# Following


async def test_following_twice_is_once(ama, shop, db, pushed, queue):
    id = await started(ama, shop)
    await follow(id)
    assert await followers(db) == [(id, PHONE)]


async def test_no_more_than_five_devices(ama, shop, db, queue):
    id = await started(ama, shop)
    for n in range(6):
        await follow(id, f"device-{n:04}")
    left = [device for _, device in await followers(db)]
    assert len(left) == 5 and "device-0005" in left and PHONE not in left


async def test_turning_it_off(ama, shop, db, pushed, queue):
    id = await started(ama, shop)
    other = await started(ama, shop, phone="0244129999")
    for _ in range(2):
        assert (await unfollow(id)).status_code == 200
    assert await followers(db) == [(other, PHONE)]


async def test_attempts_are_limited(ama, shop, db, queue, monkeypatch):
    monkeypatch.setattr(settings, "FOLLOWS_PER_VISITOR", 3)
    id = (await pay(ama, shop)).json()["id"]
    codes = [(await follow(id, f"device-{n:04}")).status_code for n in range(5)]
    assert codes == [200, 200, 200, 429, 429]


@pytest.mark.parametrize("device", ["", "short", "x" * 300, "has space here", 5])
async def test_a_strange_device_is_refused(ama, shop, queue, device):
    id = (await pay(ama, shop)).json()["id"]
    assert (await follow(id, device)).status_code == 422


async def test_an_unknown_payment(queue):
    assert (await follow(uuid.uuid4())).status_code == 404


async def test_off_without_keys(ama, shop, db):
    id = (await pay(ama, shop)).json()["id"]
    assert (await follow(id)).status_code == 503


# When nothing more can happen


async def move(db, id, **values):
    await db.exec(update(Payment).where(Payment.id == uuid.UUID(id)).values(**values))
    await db.commit()


async def test_a_payment_that_failed(ama, shop, db, queue):
    id = await started(ama, shop, phone="0244120001")
    assert await can_change(id)
    await later(db, 10)
    assert not await can_change(id)
    assert (await follow(id, "another-device")).status_code == 409
    # Kept a day, because the money can still arrive
    await refunds.forget_followers()
    assert len(await followers(db)) == 1
    await move(db, id, completed_at=utc_now() - 2 * DAY)
    await refunds.forget_followers()
    assert await followers(db) == []


async def test_a_payment_too_old_to_refund(ama, shop, db, queue):
    old = await started(ama, shop)
    kept = await started(ama, shop, phone="0244129999")
    waiting = await started(ama, shop, phone="0244128888")
    await move(db, waiting, created_at=utc_now() - 200 * DAY)
    for id, days in ((old, 90), (kept, 89)):
        await payments.apply_result(
            uuid.UUID(id), ChargeResult(ChargeStatus.PAID, amount=50_00), db
        )
        assert await can_change(id)
        await move(db, id, completed_at=utc_now() - days * DAY)
    assert not await can_change(old)
    assert (await follow(old)).status_code == 409
    await refunds.forget_followers()
    assert {id for id, _ in await followers(db)} == {kept, waiting}


async def test_a_full_refund(ama, shop, db, queue):
    id = await sale(ama, shop, db)
    assert (await follow(id)).status_code == 200
    # Something to refund the fee from
    await sale(ama, shop, db)
    made = (await refund(ama, shop, id, 50_00)).json()["id"]
    # On its way: the customer still hears when it arrives, however old the payment is
    assert await can_change(id)
    await move(db, id, completed_at=utc_now() - 100 * DAY)
    await refunds.forget_followers()
    assert len(await followers(db)) == 1

    await refunds.apply_result(
        uuid.UUID(made), RefundResult(RefundState.REFUNDED, amount=50_00)
    )
    assert not await can_change(id)
    await refunds.forget_followers()
    assert len(await followers(db)) == 1  # the message may still be on its way
    await db.exec(update(Refund).values(completed_at=utc_now() - 2 * DAY))
    await db.commit()
    await refunds.forget_followers()
    assert await followers(db) == []
