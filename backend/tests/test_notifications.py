"""Push notifications add to the app and the emails. Nothing here contacts Google"""

import json
import uuid
from datetime import timedelta
from unittest.mock import patch
from urllib.parse import parse_qs

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from loguru import logger
from sqlmodel import select, update

from backend.app.auth.models import AccountStatus, User, UserSession, utc_now
from backend.app.core.config import settings
from backend.app.merchants.models import MerchantMember, MerchantRole
from backend.app.merchants.service import new_merchant
from backend.app.notifications import firebase, service
from backend.app.notifications.models import Device
from backend.app.notifications.tasks import send_notification_task
from backend.app.payments import refunds
from backend.app.payments import service as payments
from backend.app.payments.models import Payment, PaymentStatus, RefundFailure
from backend.app.payments.providers import (
    ChargeResult,
    ChargeStatus,
    RefundResult,
    RefundState,
)
from backend.app.payouts import payday
from backend.app.payouts.models import PayoutFailure
from backend.app.payouts.providers import PayoutResult, PayoutState
from backend.tests.conftest import AUTH, activated, client, log_in
from backend.tests.test_change_account import OTHER
from backend.tests.test_payments import later, pay
from backend.tests.test_payout_account import add, set_role
from backend.tests.test_payouts import sell
from backend.tests.test_refunds import refund

API = "/api/v1/notifications"
PRIVATE_KEY = (
    rsa.generate_private_key(public_exponent=65537, key_size=2048)
    .private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    .decode()
)
KEYS = {
    "FIREBASE_PROJECT_ID": "test-project",
    "FIREBASE_API_KEY": "public-key",
    "FIREBASE_APP_ID": "public-app",
    "FIREBASE_SENDER_ID": "123",
    "FIREBASE_VAPID_KEY": "public-vapid",
    "FIREBASE_CLIENT_EMAIL": "sender@test-project.example",
    # As it is in a settings file, on one line
    "FIREBASE_PRIVATE_KEY": PRIVATE_KEY.replace("\n", "\\n"),
}


class Pushed(list):
    """What Firebase was asked to send, as (device, message)"""

    async def settle(self, waiting) -> None:
        jobs, waiting[:] = waiting[:], []
        for kwargs in jobs:
            await service.deliver(**json.loads(json.dumps(kwargs)))

    @property
    def titles(self) -> list[str]:
        return [message.title for _, message in self]


@pytest.fixture
def queue(monkeypatch) -> list[dict]:
    """Jobs for the background, not done yet"""
    for name, value in KEYS.items():
        monkeypatch.setattr(settings, name, value)
    waiting: list[dict] = []
    monkeypatch.setattr(
        send_notification_task,
        "apply_async",
        lambda kwargs, **_: waiting.append(kwargs),
    )
    return waiting


@pytest.fixture
def pushed(queue, monkeypatch) -> Pushed:
    sent = Pushed()
    sent.gone = set()

    async def send(message, devices):
        sent.extend((token, message) for token in devices)
        return sent.gone & set(devices)

    monkeypatch.setattr(firebase, "send", send)
    return sent


async def turn_on(who, token="phone-1" + "x" * 20):
    r = await who.post(f"{API}/devices", json={"installation_id": token})
    assert r.status_code == 200, r.text
    return token


async def sale(who, shop, db, amount=50_00):
    id = (await pay(who, shop, amount)).json()["id"]
    await later(db, 10)
    return id


async def devices(db) -> list[Device]:
    db.expire_all()
    return list((await db.exec(select(Device))).all())


# Turning on


async def test_the_browser_gets_only_public_values(queue):
    r = await client().get(f"{API}/config")
    assert r.json() == {
        "firebase": {
            "project_id": "test-project",
            "api_key": "public-key",
            "app_id": "public-app",
            "sender_id": "123",
            "vapid_key": "public-vapid",
        }
    }
    assert "PRIVATE" not in r.text and "sender@" not in r.text


@pytest.mark.parametrize("missing", KEYS)
async def test_off_unless_every_key_is_there(
    ama, shop, db, queue, monkeypatch, missing
):
    monkeypatch.setattr(settings, missing, "")
    assert (await client().get(f"{API}/config")).json() == {"firebase": None}
    r = await ama.post(f"{API}/devices", json={"installation_id": "x" * 30})
    assert r.status_code == 503
    await sale(ama, shop, db)
    assert queue == []


async def test_a_payment_is_heard(ama, shop, db, pushed, queue):
    phone = await turn_on(ama)
    id = await sale(ama, shop, db)
    await pushed.settle(queue)
    [(to, message)] = pushed
    assert to == phone
    assert message.title == "GHS 50.00 received"
    assert "Simulated" in message.body
    assert message.path == "/dashboard/payments"
    assert id in message.tag


async def test_nobody_is_told_before_they_turn_it_on(ama, shop, db, pushed, queue):
    await sale(ama, shop, db)
    await pushed.settle(queue)
    assert pushed == []


async def test_each_event_once(ama, shop, db, pushed, queue):
    await turn_on(ama)
    id = uuid.UUID(await sale(ama, shop, db))
    paid = ChargeResult(ChargeStatus.PAID, amount=50_00)
    for _ in range(3):
        await payments.apply_result(id, paid, db)
    await pushed.settle(queue)
    assert len(pushed) == 1


async def test_only_paid_payments(ama, shop, db, pushed, queue):
    await turn_on(ama)
    await pay(ama, shop, phone="0244120001")
    await later(db, 10)
    assert queue == []


async def test_registering_again_changes_nothing(ama, shop, db, pushed, queue):
    for _ in range(3):
        await turn_on(ama)
    assert len(await devices(db)) == 1
    other = await turn_on(ama, "laptop" + "y" * 20)
    await sale(ama, shop, db)
    await pushed.settle(queue)
    assert len(pushed) == 2 and other in [to for to, _ in pushed]


async def test_no_more_than_ten_devices(ama, db, pushed):
    for n in range(12):
        await turn_on(ama, f"device-{n:02}" + "x" * 20)
    left = {d.installation_id[:9] for d in await devices(db)}
    assert len(left) == 10
    assert "device-11" in left and "device-00" not in left


@pytest.mark.parametrize("token", ["", "short", "x" * 300, "has space" * 5, 5])
async def test_a_strange_device_is_refused(ama, queue, token):
    r = await ama.post(f"{API}/devices", json={"installation_id": token})
    assert r.status_code == 422


async def test_signed_out_visitors_have_no_devices(queue):
    for path in ("devices", "devices/forget"):
        r = await client().post(f"{API}/{path}", json={"installation_id": "x" * 30})
        assert r.status_code == 401


# Who hears what

HEARS = {
    MerchantRole.OWNER: {
        "payment_received",
        "payout_sent",
        "payout_problem",
        "account_changed",
        "refund_failed",
    },
    MerchantRole.ADMIN: {"payment_received", "payout_sent", "refund_failed"},
    MerchantRole.CASHIER: {"payment_received"},
    MerchantRole.DEVELOPER: set(),
}


@pytest.mark.parametrize("role", MerchantRole)
async def test_each_role_hears_its_own_kinds(ama, shop, db, pushed, queue, role):
    await turn_on(ama)
    await set_role(db, role)
    merchant = uuid.UUID(shop.rsplit("/", 1)[1])
    r = await ama.get(f"{shop}/notifications")
    assert {k["kind"] for k in r.json()["kinds"]} == HEARS[role]
    heard = set()
    for event in service.Event:
        service.notify(event, merchant, uuid.uuid4(), 5_00, simulated=True)
        await pushed.settle(queue)
        if pushed:
            heard.add(service.NEWS[event].kind.value)
            pushed.clear()
    assert heard == HEARS[role]


async def test_the_role_counts_when_it_is_sent(ama, shop, db, pushed, queue):
    await turn_on(ama)
    await sale(ama, shop, db)
    await set_role(db, MerchantRole.DEVELOPER)
    await pushed.settle(queue)
    assert pushed == []


async def test_someone_who_left_the_team(ama, shop, db, pushed, queue):
    await turn_on(ama)
    await sale(ama, shop, db)
    await db.delete((await db.exec(select(MerchantMember))).one())
    await db.commit()
    await pushed.settle(queue)
    assert pushed == []


async def test_only_the_shop_it_is_about(ama, shop, db, outbox, pushed, queue):
    await activated(outbox, "kofi@example.com")
    kofi = await log_in(outbox, "kofi@example.com")
    await turn_on(kofi, "kofis-phone" + "k" * 20)
    mine = await turn_on(ama)
    await sale(ama, shop, db)
    await pushed.settle(queue)
    assert [to for to, _ in pushed] == [mine]


# Choices


async def choose(who, shop, kind, on):
    return await who.post(f"{shop}/notifications", json={"kind": kind, "on": on})


async def choices(who, shop) -> dict[str, bool]:
    r = await who.get(f"{shop}/notifications")
    assert r.status_code == 200, r.text
    return {k["kind"]: k["on"] for k in r.json()["kinds"]}


async def test_each_kind_can_be_switched_off(ama, shop, db, pushed, queue):
    await turn_on(ama)
    assert all((await choices(ama, shop)).values())
    for _ in range(2):  # also when the first reply was lost
        r = await choose(ama, shop, "payment_received", False)
        assert r.status_code == 200
    now = await choices(ama, shop)
    assert [k for k, on in now.items() if not on] == ["payment_received"]
    await sale(ama, shop, db)
    await pushed.settle(queue)
    assert pushed == []

    for _ in range(2):
        await choose(ama, shop, "payment_received", True)
    await sale(ama, shop, db)
    await pushed.settle(queue)
    assert len(pushed) == 1


async def test_a_changed_account_is_always_told(ama, shop, queue):
    r = await choose(ama, shop, "account_changed", False)
    assert r.status_code == 409
    kinds = (await ama.get(f"{shop}/notifications")).json()["kinds"]
    assert [k["kind"] for k in kinds if k["always_on"]] == ["account_changed"]
    assert (await choices(ama, shop))["account_changed"] is True


async def test_choices_are_for_one_person_in_one_shop(ama, shop, db, outbox, queue):
    """Two people in the same two shops"""
    await activated(outbox, "kofi@example.com")
    kofi = await log_in(outbox, "kofi@example.com")
    other = new_merchant("Second Shop")
    db.add(other)
    await db.flush()
    people = (await db.exec(select(User.id, User.email))).all()
    first = uuid.UUID(shop.rsplit("/", 1)[1])
    for id, email in people:
        shops = [other.id] if email.startswith("ama") else [other.id, first]
        for merchant in shops:
            db.add(
                MerchantMember(
                    user_id=id, merchant_id=merchant, role=MerchantRole.ADMIN
                )
            )
    await db.commit()
    second = f"/api/v1/merchants/{other.id}"
    await choose(ama, shop, "payout_sent", False)
    assert (await choices(ama, shop))["payout_sent"] is False
    assert (await choices(ama, second))["payout_sent"] is True
    assert (await choices(kofi, shop))["payout_sent"] is True


async def test_a_kind_that_is_not_for_your_role(ama, shop, db, queue):
    await set_role(db, MerchantRole.CASHIER)
    assert (await choose(ama, shop, "payout_sent", False)).status_code == 403
    assert (await choose(ama, shop, "nonsense", False)).status_code == 422


async def test_another_shops_choices(ama, shop, db, queue):
    other = new_merchant("Kofi's Shop")
    db.add(other)
    await db.commit()
    path = f"/api/v1/merchants/{other.id}"
    assert (await ama.get(f"{path}/notifications")).status_code == 404
    assert (await choose(ama, path, "payout_sent", False)).status_code == 404
    assert (await client().get(f"{shop}/notifications")).status_code == 401


# Forgetting a device


async def test_signing_out_forgets_that_device_only(
    ama, shop, db, outbox, pushed, queue
):
    laptop = await log_in(outbox, "ama@example.com")
    await turn_on(ama)
    kept = await turn_on(laptop, "laptop" + "y" * 20)
    await sale(ama, shop, db)
    assert (await ama.post(f"{AUTH}/logout")).status_code == 200
    assert [d.installation_id for d in await devices(db)] == [kept]
    await pushed.settle(queue)
    assert [to for to, _ in pushed] == [kept]


async def test_a_new_password_forgets_every_device(ama, db, outbox, pushed):
    await turn_on(ama)
    await client().post(f"{AUTH}/forgot-password", json={"email": "ama@example.com"})
    r = await client().post(
        f"{AUTH}/reset-password",
        json={"token": outbox[-1].token, "new_password": "another-horse-2"},
    )
    assert r.status_code == 200, r.text
    assert await devices(db) == []


@pytest.mark.parametrize("ended", ["expired", "locked"])
async def test_someone_who_can_no_longer_sign_in(ama, shop, db, pushed, queue, ended):
    await turn_on(ama)
    await sale(ama, shop, db)
    if ended == "expired":
        await db.exec(update(UserSession).values(expires_at=utc_now()))
    else:
        await db.exec(update(User).values(status=AccountStatus.LOCKED))
    await db.commit()
    await pushed.settle(queue)
    assert pushed == []


async def test_a_device_moves_to_who_signs_in_next(
    ama, shop, db, outbox, pushed, queue
):
    phone = await turn_on(ama)
    await activated(outbox, "kofi@example.com")
    await turn_on(await log_in(outbox, "kofi@example.com"), phone)
    await sale(ama, shop, db)
    await pushed.settle(queue)
    assert pushed == []
    assert len(await devices(db)) == 1


async def test_turning_off_on_this_device(ama, db, outbox, pushed):
    phone = await turn_on(ama)
    await activated(outbox, "kofi@example.com")
    kofi = await log_in(outbox, "kofi@example.com")
    await kofi.post(f"{API}/devices/forget", json={"installation_id": phone})
    assert len(await devices(db)) == 1  # not Kofi's to forget
    for _ in range(2):
        r = await ama.post(f"{API}/devices/forget", json={"installation_id": phone})
        assert r.status_code == 200
    assert await devices(db) == []


async def test_what_firebase_says_is_gone_is_forgotten(ama, shop, db, pushed, queue):
    gone = await turn_on(ama)
    kept = await turn_on(ama, "laptop" + "y" * 20)
    pushed.gone = {gone}
    await sale(ama, shop, db)
    await pushed.settle(queue)
    assert len(pushed) == 2
    assert [d.installation_id for d in await devices(db)] == [kept]


# When it is told


async def test_a_payout_that_arrives(ama, shop, outbox, db, pushed, queue):
    await add(ama, shop, outbox)
    await turn_on(ama)
    await sell(ama, shop, db, when=utc_now())
    queue.clear()
    [payout] = await payday.pay_now()
    assert queue == []  # only on its way
    for _ in range(2):
        await payday.apply_result(
            payout.id, PayoutResult(PayoutState.PAID, amount=payout.amount)
        )
    await pushed.settle(queue)
    [(_, message)] = pushed
    assert message.title == "Payout of GHS 98.05 sent"
    assert message.path == "/dashboard/payouts" and "Simulated" in message.body


async def test_a_payout_that_fails_or_waits(
    ama, shop, outbox, db, pushed, queue, monkeypatch
):
    await add(ama, shop, outbox)
    await turn_on(ama)
    await sell(ama, shop, db, when=utc_now())
    queue.clear()
    [payout] = await payday.pay_now()
    emails = len(outbox)
    await payday.apply_result(
        payout.id, PayoutResult(PayoutState.FAILED, reason=PayoutFailure.PROVIDER)
    )
    await pushed.settle(queue)
    assert pushed.titles == ["Your payout of GHS 98.05 failed"]
    assert len(outbox) == emails + 1  # the email goes too

    pushed.clear()
    monkeypatch.setattr(settings, "CHECK_PAYOUTS_ABOVE", 50_00)
    await payday.pay_now()
    await pushed.settle(queue)
    assert pushed.titles == ["Your payout of GHS 98.05 waits for a check"]
    assert len(outbox) == emails + 2


async def test_a_changed_account(ama, shop, outbox, pushed, queue):
    await turn_on(ama)
    await add(ama, shop, outbox)
    assert queue == []  # the first one changes nothing
    await add(ama, shop, outbox, OTHER)
    await pushed.settle(queue)
    [(_, message)] = pushed
    assert message.title == "Your payout account was changed"
    assert message.path == "/dashboard/payouts"
    assert "account" in outbox[-1].subject.lower()


async def test_a_refund_that_fails(ama, shop, db, pushed, queue):
    await turn_on(ama)
    id = await sale(ama, shop, db)
    queue.clear()
    made = (await refund(ama, shop, id, 10_00)).json()["id"]
    assert queue == []
    for _ in range(2):
        await refunds.apply_result(
            uuid.UUID(made),
            RefundResult(RefundState.FAILED, reason=RefundFailure.ACCOUNT),
        )
    await pushed.settle(queue)
    [(_, message)] = pushed
    assert message.title == "A refund of GHS 10.00 failed"
    assert message.path == "/dashboard"


async def test_nothing_private_is_sent_or_logged(ama, shop, outbox, db, pushed, queue):
    lines: list[str] = []
    sink = logger.add(lambda line: lines.append(str(line)), level="DEBUG")
    try:
        phone = await turn_on(ama)
        await sale(ama, shop, db)
        jobs = json.dumps(queue)
        merchant = uuid.UUID(shop.rsplit("/", 1)[1])
        for event in service.Event:
            service.notify(event, merchant, uuid.uuid4(), 5_00, simulated=True)
        pushed.gone = {phone}
        await pushed.settle(queue)
    finally:
        logger.remove(sink)
    texts = " ".join(f"{m.title} {m.body}" for _, m in pushed)
    assert all("Simulated" in m.body for _, m in pushed)
    for private in ("Ama", "Mensah", "Shop", "024", "0000", "@", "•"):
        assert private not in texts
    assert phone not in jobs and phone not in "".join(lines)


async def test_real_ones_do_not_say_simulated(ama, shop, pushed, queue):
    await turn_on(ama)
    merchant = uuid.UUID(shop.rsplit("/", 1)[1])
    for event in service.Event:
        service.notify(event, merchant, uuid.uuid4(), 5_00, simulated=False)
    await pushed.settle(queue)
    assert pushed and not any("imulated" in m.title + m.body for _, m in pushed)


# When something goes wrong


async def test_the_money_is_safe_when_nothing_can_be_queued(
    ama, shop, db, queue, monkeypatch
):
    await turn_on(ama)

    def broken(*_, **__):
        raise ConnectionError("no broker")

    monkeypatch.setattr(send_notification_task, "apply_async", broken)
    await sale(ama, shop, db)
    db.expire_all()
    assert (await db.exec(select(Payment))).one().status == PaymentStatus.PAID


async def test_firebase_not_answering(ama, shop, db, queue, monkeypatch):
    await turn_on(ama)
    await sale(ama, shop, db)

    async def broken(*_):
        raise httpx.ConnectTimeout("no answer")

    monkeypatch.setattr(firebase, "send", broken)
    await Pushed().settle(queue)  # does not raise
    assert len(await devices(db)) == 1


# Talking to Firebase


@pytest.fixture
def google(queue, monkeypatch):
    """Stands in for Google's two addresses"""
    monkeypatch.setattr(firebase, "_access", None)
    calls: list[httpx.Request] = []
    replies: dict[str, httpx.Response] = {}

    def answer(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if request.url.host == "oauth2.googleapis.com":
            return replies.get("oauth") or httpx.Response(
                200, json={"access_token": "secret-access", "expires_in": 3600}
            )
        token = json.loads(request.content)["message"]["fid"]
        return replies.get(token) or httpx.Response(200, json={"name": "sent"})

    monkeypatch.setattr(
        firebase,
        "_client",
        lambda: httpx.AsyncClient(transport=httpx.MockTransport(answer)),
    )
    return calls, replies


MESSAGE = firebase.Message("Title", "Body", "/dashboard", "tag:1")


async def test_what_firebase_receives(google):
    calls, _ = google
    assert await firebase.send(MESSAGE, ["a", "b"]) == set()
    sign_in, *sends = calls
    form = parse_qs(sign_in.content.decode())
    claims = jwt.decode(
        form["assertion"][0], options={"verify_signature": False}, algorithms=["RS256"]
    )
    assert claims["iss"] == KEYS["FIREBASE_CLIENT_EMAIL"]
    assert claims["aud"] == "https://oauth2.googleapis.com/token"
    assert claims["scope"].endswith("firebase.messaging")
    for request in sends:
        assert request.url.path == "/v1/projects/test-project/messages:send"
        assert request.headers["authorization"] == "Bearer secret-access"
        body = json.loads(request.content)["message"]
        assert body["data"] == {
            "title": "Title",
            "body": "Body",
            "path": "/dashboard",
            "tag": "tag:1",
        }
    # Signs in only once
    await firebase.send(MESSAGE, ["a"])
    assert len(calls) == 4


def refused(status: int, code: str) -> httpx.Response:
    return httpx.Response(
        status, json={"error": {"status": code, "details": [{"errorCode": code}]}}
    )


async def test_which_devices_are_gone(google):
    _, replies = google
    replies["gone"] = refused(404, "UNREGISTERED")
    replies["other-project"] = refused(403, "SENDER_ID_MISMATCH")
    replies["busy"] = refused(503, "UNAVAILABLE")
    replies["invalid"] = refused(400, "INVALID_ARGUMENT")
    replies["not-found"] = refused(404, "NOT_FOUND")  # the project, not the device
    lines: list[str] = []
    sink = logger.add(lambda line: lines.append(str(line)), level="DEBUG")
    try:
        gone = await firebase.send(MESSAGE, [*replies, "fine"])
    finally:
        logger.remove(sink)
    assert gone == {"gone", "other-project"}
    assert "secret-access" not in "".join(lines)


async def test_an_old_sign_in_is_replaced(google):
    calls, _ = google
    await firebase.send(MESSAGE, ["a"])
    with patch.object(firebase, "utc_now", lambda: utc_now() + timedelta(hours=1)):
        await firebase.send(MESSAGE, ["a"])
    assert [c.url.host for c in calls].count("oauth2.googleapis.com") == 2


async def test_a_refused_key(google, ama, shop, db, queue):
    _, replies = google
    replies["oauth"] = httpx.Response(400, json={"error": "invalid_grant"})
    await turn_on(ama)
    await sale(ama, shop, db)
    lines: list[str] = []
    sink = logger.add(lambda line: lines.append(str(line)), level="ERROR")
    try:
        await Pushed().settle(queue)
    finally:
        logger.remove(sink)
    assert "PRIVATE" not in "".join(lines) and len(lines) == 1
    assert len(await devices(db)) == 1
