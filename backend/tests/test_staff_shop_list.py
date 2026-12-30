"""Our staff see the shops without searching first, but no more of them than a name"""

import uuid
from datetime import timedelta

import pytest

from backend.app.auth.models import StaffRole, utc_now
from backend.app.merchants.service import new_merchant
from backend.tests.conftest import client
from backend.tests.test_checking_businesses import approve, id_of_papers
from backend.tests.test_papers import send
from backend.tests.test_pausing import pause, someone
from backend.tests.test_staff_shops import SHOPS, id_of, log


@pytest.fixture
async def efua(outbox):
    return await someone(outbox, "efua", StaffRole.ADMIN, "10.0.0.9")


async def listed(who, **query) -> dict:
    r = await who[0].get(SHOPS, params=query)
    assert r.status_code == 200, r.text
    return r.json()


async def names(who, **query) -> list[str]:
    return [s["business_name"] for s in (await listed(who, **query))["shops"]]


async def open_shops(db, count: int, same_moment=False) -> None:
    now = utc_now()
    for i in range(count):
        shop = new_merchant(f"Stall {i:02}")
        shop.created_at = now - timedelta(days=0 if same_moment else count - i)
        db.add(shop)
    await db.commit()


async def test_newest_first(efua, db):
    await open_shops(db, 3)
    assert await names(efua) == ["Stall 02", "Stall 01", "Stall 00"]


async def test_no_shops_yet(efua):
    assert await listed(efua) == {"shops": [], "next": None}


async def test_only_what_helps_to_choose(efua, ama, shop, db):
    me = (await ama.get("/api/v1/auth/me")).json()["merchants"][0]
    page = await listed(efua)
    [found] = page["shops"]
    assert found.pop("created_at")
    # No email, phone or balance. Those are on its page, where a visit is in the log
    assert page == {
        "shops": [
            {
                "id": id_of(shop),
                "code": me["code"],
                "business_name": "Ama's Shop",
                "paused": "none",
                "papers_wait": False,
            }
        ],
        "next": None,
    }
    assert await log(db) == []


@pytest.mark.parametrize("same_moment", [False, True])
async def test_25_at_a_time(efua, db, same_moment):
    await open_shops(db, 60, same_moment)
    ids, before = [], {}
    for expected in (25, 25, 10):
        page = await listed(efua, **before)
        assert len(page["shops"]) == expected
        ids += [shop["id"] for shop in page["shops"]]
        before = {"before": page["next"]}
    assert page["next"] is None and len(set(ids)) == 60


async def test_a_new_shop_moves_nothing_on_the_next_page(efua, db):
    await open_shops(db, 30)
    first = await listed(efua)
    db.add(new_merchant("Just opened"))
    await db.commit()
    older = await names(efua, before=first["next"])
    assert older == [f"Stall {i:02}" for i in range(4, -1, -1)]
    assert (await names(efua))[0] == "Just opened"


@pytest.mark.parametrize("level", ["payouts", "all"])
async def test_the_paused_ones(efua, ama, shop, db, level):
    await open_shops(db, 2)
    assert await names(efua, show="paused") == []
    assert (await pause(efua, shop, level, about_fraud=True)).status_code == 200
    [found] = (await listed(efua, show="paused"))["shops"]
    assert (found["business_name"], found["paused"]) == ("Ama's Shop", level)
    assert "fraud" not in str(found)
    assert len(await names(efua)) == 3


async def test_those_whose_papers_wait(efua, ama, shop, db):
    await open_shops(db, 2)
    assert await names(efua, show="papers") == []
    assert (await send(ama, shop)).status_code == 201
    [found] = (await listed(efua, show="papers"))["shops"]
    assert found["business_name"] == "Ama's Shop" and found["papers_wait"]
    assert [s["papers_wait"] for s in (await listed(efua))["shops"]].count(True) == 1

    assert (await approve(efua, await id_of_papers(db))).status_code == 200
    assert await names(efua, show="papers") == []


async def test_older_ones_of_a_filter(efua, db):
    await open_shops(db, 60)
    for shop in (await listed(efua))["shops"]:
        await pause(efua, shop["id"])
    page = await listed(efua, show="paused")
    assert len(page["shops"]) == 25 and page["next"] is None


@pytest.mark.parametrize("role", list(StaffRole))
async def test_every_role_sees_it(outbox, shop, role):
    who = await someone(outbox, "kojo", role, "10.0.0.8")
    assert await names(who) == ["Ama's Shop"]


async def test_nobody_else_does(ama, shop):
    assert (await ama.get(SHOPS)).status_code == 404
    assert (await client().get(SHOPS)).status_code == 401


async def test_what_cannot_be_asked(efua, shop):
    for query in ({"show": "fraud"}, {"before": "x"}):
        assert (await efua[0].get(SHOPS, params=query)).status_code == 422
    r = await efua[0].get(SHOPS, params={"before": str(uuid.uuid4())})
    assert r.status_code == 404
