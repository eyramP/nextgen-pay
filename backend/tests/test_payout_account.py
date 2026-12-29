import asyncio
import uuid
from datetime import timedelta
from types import SimpleNamespace

import pytest
from loguru import logger
from sqlmodel import select, update

from backend.app.auth.models import utc_now
from backend.app.core.config import settings
from backend.app.core.emails import messages
from backend.app.merchants.models import Merchant, MerchantMember, MerchantRole
from backend.app.merchants.service import new_merchant
from backend.app.payouts import simulator
from backend.app.payouts.models import PayoutAccount
from backend.tests.conftest import AUTH, PASSWORD, activated, client, log_in

WALLET = {"institution": "mtn", "number": "024 412 3456"}
BANK = {"institution": "gcb", "number": "1011 0100 4567"}


async def look_up(who, shop, details=WALLET):
    """Which name belongs to these details"""
    return await who.post(f"{shop}/payout-account/checks", json=details)


async def send_code(who, shop, id):
    return await who.post(f"{shop}/payout-account/checks/{id}/code")


async def confirm(who, shop, id, code):
    return await who.post(
        f"{shop}/payout-account/checks/{id}/confirm", json={"code": code}
    )


async def account(who, shop):
    r = await who.get(f"{shop}/payout-account")
    assert r.status_code == 200, r.text
    return r.json()["account"]


async def add(who, shop, outbox, details=WALLET):
    id = (await look_up(who, shop, details)).json()["id"]
    assert (await send_code(who, shop, id)).status_code == 200
    r = await confirm(who, shop, id, outbox[-1].code)
    assert r.status_code == 200, r.text
    return r.json()


async def set_role(db, role):
    await db.exec(update(MerchantMember).values(role=role))
    await db.commit()


async def test_from_a_number_to_an_account(ama, shop, outbox):
    assert await account(ama, shop) is None

    r = await look_up(ama, shop)
    assert r.status_code == 201, r.text
    found = r.json()
    assert found["holder_name"]
    assert found["simulated"] is True
    assert found["institution_name"] == "MTN MoMo"
    assert found["number"] == "024 ••• 3456"
    # Nothing is saved as the account before the code
    assert await account(ama, shop) is None

    assert (await send_code(ama, shop, found["id"])).status_code == 200
    email = outbox[-1]
    assert email.to == "ama@example.com"
    assert "024 ••• 3456" in email.body
    assert f"{found['holder_name']} (simulated name)" in email.body
    assert "Ama's Shop" in email.body

    r = await confirm(ama, shop, found["id"], email.code)
    assert r.status_code == 200, r.text
    assert r.json() == found
    assert await account(ama, shop) == found


async def test_a_bank_account(ama, shop, outbox, db):
    added = await add(ama, shop, outbox, BANK)
    assert added["institution_name"] == "GCB Bank"
    assert added["number"] == "••• 4567"
    saved = (await db.exec(select(PayoutAccount))).one()
    assert saved.number == "101101004567"
    assert saved.holder_name == added["holder_name"]


async def test_the_banks_to_choose_from(ama, shop):
    body = (await ama.get(f"{shop}/payout-account")).json()
    assert {"code": "gcb", "name": "GCB Bank"} in body["banks"]
    assert "mtn" not in [bank["code"] for bank in body["banks"]]


@pytest.mark.parametrize(
    "details,says",
    [
        ({"institution": "mtn", "number": "123"}, "Ghana mobile number"),
        ({"institution": "gcb", "number": "024 412 3456 x"}, "account number"),
        ({"institution": "gcb", "number": "12345"}, "account number"),
        ({"institution": "gcb", "number": "١٢٣٤٥٦٧٨٩٠١٢"}, "account number"),
        ({"institution": "nobank", "number": "1011010045678"}, "Choose"),
        ({"institution": "card", "number": "4242424242424242"}, "Choose"),
        # The simulator knows nobody with this number
        ({"institution": "mtn", "number": "0244120009"}, "can't find"),
    ],
)
async def test_details_that_cannot_be_used(ama, shop, details, says, db):
    r = await look_up(ama, shop, details)
    assert r.status_code == 422
    assert says in r.json()["detail"]["message"]
    assert (await db.exec(select(PayoutAccount))).all() == []


async def test_no_answer_about_the_name(ama, shop, monkeypatch):
    async def silent(self, institution, number):
        await asyncio.sleep(5)

    monkeypatch.setattr(simulator.SimulatedPayouts, "holder", silent)
    monkeypatch.setattr("backend.app.payouts.service.PROVIDER_TIMEOUT_SECONDS", 0.05)
    assert (await look_up(ama, shop)).status_code == 503


async def test_a_wrong_code(ama, shop, outbox):
    id = (await look_up(ama, shop)).json()["id"]
    # Before any code was sent
    assert (await confirm(ama, shop, id, "123456")).status_code == 400
    await send_code(ama, shop, id)
    right = outbox[-1].code
    wrong = "000000" if right != "000000" else "111111"
    for _ in range(settings.LOGIN_ATTEMPTS):
        r = await confirm(ama, shop, id, wrong)
        # Not 401, which would sign the person out
        assert r.status_code == 400
    # The right one no longer works after too many tries
    assert (await confirm(ama, shop, id, right)).status_code == 400
    assert await account(ama, shop) is None
    # A new one does
    await send_code(ama, shop, id)
    assert (await confirm(ama, shop, id, outbox[-1].code)).status_code == 200


async def test_guesses_at_once_are_all_counted(ama, shop, outbox):
    id = (await look_up(ama, shop)).json()["id"]
    await send_code(ama, shop, id)
    right = outbox[-1].code
    wrong = "000000" if right != "000000" else "111111"
    await asyncio.gather(*(confirm(ama, shop, id, wrong) for _ in range(5)))
    assert (await confirm(ama, shop, id, right)).status_code == 400


async def test_an_old_code(ama, shop, outbox, db):
    id = (await look_up(ama, shop)).json()["id"]
    await send_code(ama, shop, id)
    await db.exec(
        update(PayoutAccount).values(code_expires_at=utc_now() - timedelta(seconds=1))
    )
    await db.commit()
    assert (await confirm(ama, shop, id, outbox[-1].code)).status_code == 400


async def test_a_code_is_for_one_account_only(ama, shop, outbox):
    first = (await look_up(ama, shop)).json()["id"]
    await send_code(ama, shop, first)
    code = outbox[-1].code
    second = (await look_up(ama, shop, BANK)).json()["id"]
    assert (await confirm(ama, shop, second, code)).status_code == 400
    await send_code(ama, shop, second)
    # Starting again forgets the first number
    assert (await confirm(ama, shop, first, code)).status_code == 404


async def test_a_sign_in_code_does_not_work_and_neither_does_the_reverse(
    ama, shop, outbox
):
    id = (await look_up(ama, shop)).json()["id"]
    await send_code(ama, shop, id)
    payout_code = outbox[-1].code
    email = "ama@example.com"
    await client().post(f"{AUTH}/login", json={"email": email, "password": PASSWORD})
    sign_in_code = outbox[-1].code
    if payout_code == sign_in_code:
        pytest.skip("One in a million: the same six numbers")
    r = await client().post(
        f"{AUTH}/login/verify", json={"email": email, "otp": payout_code}
    )
    assert r.status_code == 401
    assert (await confirm(ama, shop, id, sign_in_code)).status_code == 400


async def test_confirming_twice_and_at_once(ama, shop, outbox, db):
    """As when the first reply was lost"""
    id = (await look_up(ama, shop)).json()["id"]
    await send_code(ama, shop, id)
    code = outbox[-1].code
    replies = await asyncio.gather(*(confirm(ama, shop, id, code) for _ in range(4)))
    assert {r.status_code for r in replies} == {200}
    assert len((await db.exec(select(PayoutAccount))).all()) == 1


async def test_only_one_account(ama, shop, outbox, db):
    added = await add(ama, shop, outbox)
    assert (await look_up(ama, shop, BANK)).status_code == 409
    assert await account(ama, shop) == added


async def test_two_owners_at_once_get_one_account(ama, shop, outbox, db):
    await activated(outbox, "kofi@example.com")
    kofi = await log_in(outbox, "kofi@example.com", ip="10.0.0.7")
    kofi_id = uuid.UUID((await kofi.get(f"{AUTH}/me")).json()["id"])
    db.add(
        MerchantMember(
            user_id=kofi_id,
            merchant_id=uuid.UUID(shop.split("/")[-1]),
            role=MerchantRole.OWNER,
        )
    )
    await db.commit()
    codes = []
    for who, details in ((ama, WALLET), (kofi, BANK)):
        id = (await look_up(who, shop, details)).json()["id"]
        await send_code(who, shop, id)
        codes.append((who, id, outbox[-1].code))
    # The other owner's code is not mine to use
    assert (await confirm(ama, shop, codes[1][1], codes[1][2])).status_code == 404
    replies = await asyncio.gather(*(confirm(w, shop, id, c) for w, id, c in codes))
    assert sorted(r.status_code for r in replies) == [200, 409]


async def test_name_checks_are_limited(ama, shop, monkeypatch):
    """Or an owner could look up the names behind any number"""
    monkeypatch.setattr(settings, "NAME_CHECKS_PER_PERSON", 2)
    assert (await look_up(ama, shop)).status_code == 201
    assert (await look_up(ama, shop)).status_code == 201
    assert (await look_up(ama, shop)).status_code == 429


async def test_codes_are_limited(ama, shop, monkeypatch, outbox):
    monkeypatch.setattr(settings, "PAYOUT_CODES_PER_PERSON", 2)
    id = (await look_up(ama, shop)).json()["id"]
    before = len(outbox)
    assert [(await send_code(ama, shop, id)).status_code for _ in range(3)] == [
        200,
        200,
        429,
    ]
    assert len(outbox) == before + 2


@pytest.mark.parametrize(
    "role,sees", [("admin", 200), ("developer", 403), ("cashier", 403)]
)
async def test_other_roles(ama, shop, outbox, db, role, sees):
    draft = (await look_up(ama, shop)).json()["id"]
    await send_code(ama, shop, draft)
    code = outbox[-1].code
    await set_role(db, MerchantRole(role))
    assert (await ama.get(f"{shop}/payout-account")).status_code == sees
    assert (await look_up(ama, shop)).status_code == 403
    assert (await send_code(ama, shop, draft)).status_code == 403
    assert (await confirm(ama, shop, draft, code)).status_code == 403


async def test_another_shop(ama, shop, db):
    draft = (await look_up(ama, shop)).json()["id"]
    other = new_merchant("Kofi's Shop")
    db.add(other)
    await db.commit()
    theirs = f"/api/v1/merchants/{other.id}"
    assert (await ama.get(f"{theirs}/payout-account")).status_code == 404
    assert (await look_up(ama, theirs)).status_code == 404
    # My draft under a shop that is also mine, but not the one it was made for
    me = (await db.exec(select(MerchantMember.user_id))).one()
    db.add(MerchantMember(user_id=me, merchant_id=other.id, role=MerchantRole.OWNER))
    await db.commit()
    assert (await send_code(ama, theirs, draft)).status_code == 404
    assert (await confirm(ama, theirs, draft, "123456")).status_code == 404


async def test_signed_out(shop):
    assert (await client().get(f"{shop}/payout-account")).status_code == 401
    assert (await look_up(client(), shop)).status_code == 401


async def test_the_whole_number_stays_with_us(ama, shop, outbox):
    lines: list[str] = []
    sink = logger.add(lambda line: lines.append(str(line)), level="DEBUG")
    try:
        added = await add(ama, shop, outbox, BANK)
        await look_up(ama, shop, {"institution": "gcb", "number": "bad 101101004567"})
    finally:
        logger.remove(sink)
    everything = "".join(lines) + outbox[-1].body + str(added)
    assert "101101004567" not in everything
    assert outbox[-1].code not in "".join(lines)
    assert added["holder_name"] not in "".join(lines)


async def test_nothing_can_be_added_in_production(ama, shop, monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    assert (await look_up(ama, shop)).status_code == 503


async def test_a_business_name_with_symbols_in_the_email(ama, shop, db, monkeypatch):
    await db.exec(update(Merchant).values(business_name="<b>Shea</b> & Soap"))
    await db.commit()
    sent = {}

    def delay(**email):
        sent.update(email)
        return SimpleNamespace(id="test")

    monkeypatch.setattr(messages.send_email_task, "delay", delay)
    id = (await look_up(ama, shop)).json()["id"]
    await send_code(ama, shop, id)
    assert "<b>Shea</b> & Soap" in sent["plain_content"]
    assert "&lt;b&gt;Shea&lt;/b&gt; &amp; Soap" in sent["html_content"]
