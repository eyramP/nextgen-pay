"""Staff find and open any shop, and everything they look at is in the log"""

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlmodel import col, select

from backend.app.auth.models import StaffRole, utc_now
from backend.app.main import app
from backend.app.merchants.models import MerchantMember
from backend.app.merchants.service import new_merchant
from backend.app.staff import shops
from backend.app.staff.models import Activity
from backend.tests.conftest import activated, client, hired, log_in, set_up
from backend.tests.test_payments import pay
from backend.tests.test_payout_account import add
from backend.tests.test_payouts import SEVEN, pay_if_due, sell, share
from backend.tests.test_refunds import refund

SHOPS = "/api/v1/staff/shops"
LISTS = ("payments", "payouts", "refunds", "notes", "activity")


@pytest.fixture
async def kojo(outbox):
    """Someone in support, signed in"""
    await hired(outbox, "kojo@example.com")
    return (await set_up(outbox, "kojo@example.com", ip="10.0.0.9"))[0]


@pytest.fixture
async def efua(outbox):
    await hired(outbox, "efua@example.com", StaffRole.ADMIN)
    return (await set_up(outbox, "efua@example.com"))[0]


async def search(who, wanted: str, **more) -> list[str]:
    r = await who.post(f"{SHOPS}/search", json={"text": wanted, **more})
    assert r.status_code == 200, r.text
    return [shop["business_name"] for shop in r.json()["shops"]]


async def log(db) -> list[tuple]:
    """Without the lines about signing in"""
    lines = await db.exec(
        select(Activity)
        .where(col(Activity.event).like("shop_%") | (Activity.event == "note_added"))
        .order_by(col(Activity.id))
        .execution_options(populate_existing=True)
    )
    return [
        (line.event, str(line.merchant_id) if line.merchant_id else None, line.detail)
        for line in lines
    ]


def id_of(shop: str) -> str:
    return shop.split("/")[-1]


def seen(shop: str) -> str:
    """The same shop, for our staff"""
    return f"{SHOPS}/{id_of(shop)}"


# Finding


async def test_finding_a_shop(kojo, ama, shop, db, outbox):
    me = (await ama.get("/api/v1/auth/me")).json()["merchants"][0]
    payment = (await pay(ama, shop)).json()["id"]
    db.add(new_merchant("Kofi 100% Chops"))
    await db.commit()

    for wanted in (
        "ama",
        "  A'S SHOP ",
        me["code"],
        me["code"][:3].upper(),
        "ama@example.com",
        "AMA@",
        payment,
        payment.upper(),
        payment[:8],
        payment.replace("-", "")[:20],
    ):
        assert "Ama's Shop" in await search(kojo, wanted), wanted
    assert await search(kojo, "0% c") == ["Kofi 100% Chops"]
    for wanted in ("___", "%%%", "nobody", "kojo@", "example.com@", str(uuid.uuid4())):
        assert await search(kojo, wanted) == [], wanted

    r = await kojo.post(f"{SHOPS}/search", json={"text": "ama@example.com"})
    assert r.json() == {
        "shops": [
            {
                "id": id_of(shop),
                "code": me["code"],
                "business_name": "Ama's Shop",
                "owners": ["ama@example.com"],
            }
        ],
        "next": None,
    }


async def test_only_the_owners_email_finds_a_shop(kojo, ama, shop, db, outbox):
    await activated(outbox, "yaw@example.com")
    yaw = (
        await (await log_in(outbox, "yaw@example.com")).get("/api/v1/auth/me")
    ).json()
    db.add(
        MerchantMember(
            user_id=uuid.UUID(yaw["id"]),
            merchant_id=uuid.UUID(id_of(shop)),
            role="CASHIER",
        )
    )
    await db.commit()
    r = await kojo.post(f"{SHOPS}/search", json={"text": "yaw@example.com"})
    # His own shop, not the one he works in
    assert len(r.json()["shops"]) == 1
    assert r.json()["shops"][0]["id"] == yaw["merchants"][0]["merchant_id"]


@pytest.mark.parametrize("wanted", ["", "am", " a ", "x" * 101, "a\x00bc", "a\nbc"])
async def test_what_cannot_be_searched(kojo, db, wanted):
    r = await kojo.post(f"{SHOPS}/search", json={"text": wanted})
    assert r.status_code == 422
    assert await log(db) == []


async def test_search_shows_25_at_a_time(kojo, db):
    db.add_all(new_merchant(f"Stall {i % 30:02}") for i in range(60))
    await db.commit()
    ids, after = [], None
    for expected in (25, 25, 10):
        more = {"after": after} if after else {}
        r = (await kojo.post(f"{SHOPS}/search", json={"text": "stall", **more})).json()
        assert len(r["shops"]) == expected
        ids += [shop["id"] for shop in r["shops"]]
        after = r["next"]
    assert after is None and len(set(ids)) == 60


async def test_every_search_is_in_the_log_without_private_parts(kojo, db):
    for wanted, logged in [
        ("Shea", "Shea"),
        ("ama.mensah@example.com", "am••• (an email)"),
        ("ama@", "am••• (an email)"),
        ("a@example.com", "a••• (an email)"),
        ("ama mensah @example.com", "am••• (an email)"),
        ("0244123456", "••• 3456"),
        ("+233 24 412 3456", "••• 3456"),
        ("Ama 024-412-3456 shop", "Ama ••• 3456 shop"),
        ("024/412/3456", "••• 3456"),
        ("1234567890123", "••• 0123"),
        (
            "0b1c2d3e-0000-4000-8000-000000000001",
            "0b1c2d3e-0000-4000-8000-000000000001",
        ),
    ]:
        await search(kojo, wanted)
        assert (await log(db))[-1] == ("shop_searched", None, logged)
    assert len(await log(db)) == 11


# Opening


async def test_opening_a_shop(kojo, ama, shop, db, outbox):
    await add(ama, shop, outbox)
    await sell(ama, shop, db, 100_00)
    r = await kojo.get(seen(shop))
    assert r.status_code == 200, r.text
    page = r.json()
    me = (await ama.get("/api/v1/auth/me")).json()["merchants"][0]
    assert page["business_name"] == "Ama's Shop" and page["code"] == me["code"]
    assert page["kind"] == "individual" and page["created_at"]
    assert (page["fee_bps"], page["payment_limit"], page["daily_limit"]) == (
        195,
        1_000_00,
        5_000_00,
    )
    assert page["balance"] == share(100_00)
    assert page["team"] == [
        {
            "name": "Ama Mensah",
            "email": "ama@example.com",
            "role": "owner",
            "status": "active",
        }
    ]
    assert page["account"]["number"] == "024 ••• 3456" and page["account"]["simulated"]
    assert page["change"] is None
    assert await log(db) == [("shop_opened", id_of(shop), None)]


async def test_its_payments_payouts_and_refunds(kojo, ama, shop, db, outbox):
    await add(ama, shop, outbox)
    sold = await sell(ama, shop, db, 740_00)
    assert (await refund(ama, shop, sold, 10_00)).status_code == 201
    assert await pay_if_due(SEVEN) == 1

    [payment] = (await kojo.get(f"{seen(shop)}/payments")).json()["payments"]
    assert payment["id"] == sold and payment["simulated"]
    assert payment["customer_phone"] == "024 ••• 0000"
    [payout] = (await kojo.get(f"{seen(shop)}/payouts")).json()["payouts"]
    assert payout["number"] == "024 ••• 3456" and payout["simulated"]
    [made] = (await kojo.get(f"{seen(shop)}/refunds")).json()["refunds"]
    assert made["payment_id"] == sold and made["amount"] == 10_00
    assert made["made_by"] == "Ama Mensah" and made["simulated"]
    assert made["customer_phone"] == "024 ••• 0000"

    everything = "".join(
        [(await kojo.get(seen(shop))).text]
        + [(await kojo.get(f"{seen(shop)}/{part}")).text for part in LISTS]
    )
    for whole in ("244120000", "244123456"):
        assert whole not in everything


async def test_a_page_at_a_time(kojo, ama, shop, db):
    sold = [await sell(ama, shop, db) for _ in range(3)]
    for id in sold:
        assert (await refund(ama, shop, id, 1_00)).status_code == 201
    for part in ("payments", "refunds"):
        first = (await kojo.get(f"{seen(shop)}/{part}?limit=2")).json()
        rest = (
            await kojo.get(f"{seen(shop)}/{part}?limit=2&before={first['next']}")
        ).json()
        assert len(first[part]) == 2 and len(rest[part]) == 1 and rest["next"] is None
        assert len({one["id"] for one in first[part] + rest[part]}) == 3
        for wrong in ("before=x", f"before={uuid.uuid4()}", "limit=0", "limit=101"):
            r = await kojo.get(f"{seen(shop)}/{part}?{wrong}")
            assert r.status_code in (404, 422), wrong


async def test_lists_belong_to_one_shop(kojo, ama, shop, db):
    sold = await sell(ama, shop, db)
    await refund(ama, shop, sold, 1_00)
    await kojo.post(f"{seen(shop)}/notes", json={"text": "Called her"})
    other = new_merchant("Kofi")
    db.add(other)
    await db.commit()
    for part in LISTS[:4]:
        page = (await kojo.get(f"{SHOPS}/{other.id}/{part}")).json()
        assert page == {part: [], "next": None}
    r = await kojo.get(f"{SHOPS}/{other.id}/payments?before={sold}")
    assert r.status_code == 404


@pytest.mark.parametrize("part", LISTS)
async def test_a_list_is_never_shown_without_a_line_in_the_log(
    kojo, shop, db, part, monkeypatch
):
    opened = ("shop_opened", id_of(shop), None)
    assert (await kojo.get(f"{seen(shop)}/{part}")).status_code == 200
    assert await log(db) == [opened]
    # More of the same page is the same visit
    for other in LISTS:
        await kojo.get(f"{seen(shop)}/{other}")
    assert await log(db) == [opened]
    monkeypatch.setattr(shops, "utc_now", lambda: utc_now() + timedelta(hours=1))
    await kojo.get(f"{seen(shop)}/{part}")
    assert await log(db) == [opened, opened]


async def test_nothing_is_shown_when_the_log_cannot_be_saved(
    kojo, shop, monkeypatch, db
):
    def broken(*_, **__):
        raise RuntimeError("No log")

    monkeypatch.setattr(shops, "record", broken)
    r = await kojo.get(seen(shop))
    assert r.status_code == 500 and "Ama" not in r.text
    r = await kojo.post(f"{SHOPS}/search", json={"text": "ama"})
    assert r.status_code == 500 and "Ama" not in r.text


async def test_every_visit_is_a_line(kojo, efua, shop, db):
    for who in (kojo, kojo, efua):
        assert (await who.get(seen(shop))).status_code == 200
    assert len(await log(db)) == 3


async def test_a_shop_that_does_not_exist(kojo, db):
    nowhere = f"{SHOPS}/{uuid.uuid4()}"
    for path in (nowhere, *(f"{nowhere}/{part}" for part in LISTS)):
        assert (await kojo.get(path)).status_code == 404
    r = await kojo.post(f"{nowhere}/notes", json={"text": "Hello"})
    assert r.status_code == 404
    assert await log(db) == []


# Notes


async def test_notes_for_colleagues(kojo, efua, ama, shop, db):
    r = await kojo.post(
        f"{seen(shop)}/notes", json={"text": "  Called about payouts.\nShe agrees.  "}
    )
    assert r.status_code == 201, r.text
    assert r.json()["text"] == "Called about payouts.\nShe agrees."
    await efua.post(f"{seen(shop)}/notes", json={"text": "Checked the account"})
    page = (await efua.get(f"{seen(shop)}/notes")).json()
    assert [n["text"] for n in page["notes"]] == [
        "Checked the account",
        "Called about payouts.\nShe agrees.",
    ]
    assert page["notes"][0]["by"] == "Efua Owusu" and page["notes"][0]["at"]
    # That it was written is in the log, not what it says
    assert ("note_added", id_of(shop), None) in await log(db)


@pytest.mark.parametrize("wrong", ["", "   ", "x" * 1001, "a\x00b"])
async def test_what_cannot_be_a_note(kojo, shop, db, wrong):
    r = await kojo.post(f"{seen(shop)}/notes", json={"text": wrong})
    assert r.status_code == 422
    assert await log(db) == []


async def test_notes_cannot_be_changed(kojo, shop, db):
    await kojo.post(f"{seen(shop)}/notes", json={"text": "Called her"})
    for change in (
        "update shopnote set text = 'Something else'",
        "delete from shopnote",
        "truncate shopnote",
    ):
        with pytest.raises(DBAPIError, match="cannot be changed"):
            await db.exec(text(change))
        await db.rollback()


async def test_notes_a_page_at_a_time(kojo, shop):
    for i in range(3):
        await kojo.post(f"{seen(shop)}/notes", json={"text": f"Note {i}"})
    first = (await kojo.get(f"{seen(shop)}/notes?limit=2")).json()
    rest = (await kojo.get(f"{seen(shop)}/notes?before={first['next']}")).json()
    assert [n["text"] for n in first["notes"] + rest["notes"]] == [
        "Note 2",
        "Note 1",
        "Note 0",
    ]


async def test_the_shop_never_sees_any_of_it(kojo, ama, shop, db, outbox):
    sold = await sell(ama, shop, db)
    outbox.clear()
    await kojo.get(seen(shop))
    await kojo.post(f"{seen(shop)}/notes", json={"text": "Zebra suspicion"})
    asked = 0
    for path, methods in app.openapi()["paths"].items():
        if "get" not in methods or "/staff/" in path:
            continue
        path = path.replace("{merchant_id}", id_of(shop)).replace("{payment_id}", sold)
        if "{" in path:
            continue
        r = await ama.get(path)
        assert "Zebra" not in r.text and "Kojo" not in r.text, path
        asked += r.status_code == 200
    assert asked >= 8
    assert not outbox


# What a colleague did


async def test_what_staff_did_before(kojo, efua, ama, shop, db):
    await kojo.get(seen(shop))
    await kojo.post(f"{seen(shop)}/notes", json={"text": "Called her"})
    await efua.get(seen(shop))
    page = (await kojo.get(f"{seen(shop)}/activity")).json()
    assert [line["event"] for line in page["lines"]] == [
        "shop_opened",
        "note_added",
        "shop_opened",
    ]
    assert page["lines"][0]["by"] == "Efua Owusu"


async def test_admins_filter_the_log_by_shop(kojo, efua, shop, db, ama):
    code = (await kojo.get(seen(shop))).json()["code"]
    await search(kojo, "ama@example.com")
    r = await efua.get("/api/v1/staff/activity", params={"shop": code.upper()})
    [line] = r.json()["lines"]
    assert line["event"] == "shop_opened"
    assert line["shop"] == {
        "id": id_of(shop),
        "code": code,
        "business_name": "Ama's Shop",
    }
    r = await efua.get("/api/v1/staff/activity", params={"event": "shop_searched"})
    assert r.json()["lines"][0]["detail"] == "am••• (an email)"
    assert r.json()["lines"][0]["shop"] is None
    r = await efua.get("/api/v1/staff/activity", params={"shop": "nothere2"})
    assert r.json() == {"lines": [], "next": None}
    r = await efua.get("/api/v1/staff/activity", params={"shop": "a\x00b"})
    assert r.status_code == 422
    # The whole log stays for admins
    assert (await kojo.get("/api/v1/staff/activity")).status_code == 403


# Who may do what


@pytest.mark.parametrize("role", list(StaffRole))
async def test_every_role_may_look(outbox, shop, role):
    await hired(outbox, "yaw@example.com", role)
    yaw = (await set_up(outbox, "yaw@example.com", ip="10.0.0.12"))[0]
    assert await search(yaw, "ama") == ["Ama's Shop"]
    assert (await yaw.get(seen(shop))).status_code == 200
    for part in LISTS:
        assert (await yaw.get(f"{seen(shop)}/{part}")).status_code == 200
    r = await yaw.post(f"{seen(shop)}/notes", json={"text": "Hello"})
    assert r.status_code == 201


async def test_for_shops_none_of_it_exists(ama, shop, db):
    paths = [seen(shop), *(f"{seen(shop)}/{part}" for part in LISTS)]
    for who, status in ((ama, 404), (client(), 401)):
        for path in paths:
            assert (await who.get(path)).status_code == status
        for path, body in (
            (f"{SHOPS}/search", {"text": "ama"}),
            (f"{seen(shop)}/notes", {"text": "Hello"}),
        ):
            assert (await who.post(path, json=body)).status_code == status
    assert await log(db) == []


async def test_staff_cannot_act_as_the_shop(kojo, efua, ama, shop, db):
    sold = await sell(ama, shop, db)
    for who in (kojo, efua):
        assert (await pay(who, shop)).status_code == 404
        assert (await refund(who, shop, sold, 1_00)).status_code == 404
        asked = {"amount": 100_00}
        assert (await who.post(f"{shop}/requests", json=asked)).status_code == 404
        assert (await who.get(f"{shop}/balance")).status_code == 404
        assert (await who.get("/api/v1/auth/me")).json()["merchants"] == []
    writes = {
        (method, path.split("/staff/")[1])
        for path, methods in app.openapi()["paths"].items()
        if "/staff/" in path
        for method in methods
        if method != "get"
    }
    # A new one here needs a second look: can it take money or act for a shop?
    assert writes == {
        ("post", "bell/seen"),
        ("post", "session/used"),
        ("post", "people/{user_id}/authenticator/reset"),
        ("post", "shops/search"),
        ("post", "shops/{merchant_id}/notes"),
        ("post", "shops/{merchant_id}/pause"),
        ("post", "shops/{merchant_id}/fee"),
        ("post", "shops/{merchant_id}/limits"),
        ("post", "payouts/{payout_id}/approve"),
        ("post", "payouts/{payout_id}/refuse"),
        ("post", "papers/{papers_id}/approve"),
        ("post", "papers/{papers_id}/refuse"),
        ("post", "shops/{merchant_id}/continue"),
        ("post", "changes/{change_id}/approve"),
        ("post", "changes/{change_id}/refuse"),
        ("post", "changes/{change_id}/take-back"),
        ("post", "holidays"),
        ("post", "people"),
        ("post", "people/{user_id}/role"),
        ("post", "people/{user_id}/remove"),
        ("post", "holidays/{day}/rename"),
        ("post", "holidays/{day}/remove"),
        ("post", "holidays/years/{year}/confirm"),
    }
