"""Admins add colleagues and change roles two by two, and remove someone alone"""

import asyncio
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import text
from sqlmodel import col, func, select

from backend.app.auth.models import StaffRole, User, utc_now
from backend.app.core.config import settings
from backend.app.core.db import async_session
from backend.app.scripts.add_staff import add_staff
from backend.app.staff import changes
from backend.app.staff.models import Activity, Authenticator, BackupCode, Event
from backend.tests.conftest import (
    AUTH,
    PASSWORD,
    activated,
    client,
    hired,
    set_up,
    sign_up,
)
from backend.tests.test_pausing import (
    STAFF,
    approve,
    ask,
    pause,
    refuse,
    someone,
    take_back,
    to_do,
)

YAW = "yaw@example.com"
REASON = "The team needs one more"


@pytest.fixture
async def efua(outbox):
    return await someone(outbox, "efua", StaffRole.ADMIN, "10.0.0.9")


@pytest.fixture
async def esi(outbox):
    return await someone(outbox, "esi", StaffRole.ADMIN, "10.0.0.6")


@pytest.fixture
async def kojo(outbox):
    return await someone(outbox, "kojo", StaffRole.COMPLIANCE, "10.0.0.8")


async def id_of(name: str) -> uuid.UUID:
    async with async_session() as session:
        found = await session.exec(
            select(User.id).where(User.email == f"{name}@example.com")
        )
        return found.one()


async def role_of(name: str) -> StaffRole | None:
    async with async_session() as session:
        found = await session.exec(
            select(User.staff_role).where(User.email == f"{name}@example.com")
        )
        return found.one()


async def ask_to_add(who, email=YAW, role="support", **other):
    data = {"email": email, "first_name": "Yaw", "last_name": "Mensah"}
    return await who[0].post(
        f"{STAFF}/people", json=data | {"role": role, "reason": REASON} | other
    )


async def ask_role(who, name: str, role: str, reason=REASON):
    return await who[0].post(
        f"{STAFF}/people/{await id_of(name)}/role",
        json={"role": role, "reason": reason},
    )


async def remove(who, name: str, code: str | None = None):
    return await who[0].post(
        f"{STAFF}/people/{await id_of(name)}/remove",
        json={"code": code or who[1].code(30)},
    )


async def signed_in(who) -> bool:
    return (await who[0].get(f"{AUTH}/me")).status_code == 200


async def waiting_for(who) -> dict:
    [change] = (await to_do(who))["waiting"]
    return change


async def lines(db, *events: Event) -> list[Activity]:
    found = await db.exec(
        select(Activity)
        .where(col(Activity.event).in_([event.value for event in events]))
        .order_by(col(Activity.id))
        .execution_options(populate_existing=True)
    )
    return list(found)


# Adding someone


async def test_a_new_colleague(efua, esi, outbox, db):
    outbox.clear()
    r = await ask_to_add(efua, "Yaw@Example.com", "finance")
    assert r.status_code == 202, r.text
    # Nothing happens yet
    assert not outbox
    assert (await db.exec(select(func.count()).select_from(User))).one() == 2

    change = await waiting_for(esi)
    assert change["kind"] == "colleague" and change["shop"] is None
    assert change["colleague"] == "Yaw Mensah" and change["reason"] == REASON
    assert change["new"] == {
        "email": YAW,
        "first_name": "Yaw",
        "last_name": "Mensah",
        "role": "finance",
    }
    r = await approve(esi, change["id"])
    assert r.status_code == 200, r.text

    # They choose a password, and set up an authenticator
    assert [m.to for m in outbox] == [YAW]
    assert "finance" in outbox[0].body and "Yaw" in outbox[0].body
    r = await client().post(
        f"{AUTH}/reset-password",
        json={"token": outbox[0].token, "new_password": PASSWORD},
    )
    assert r.status_code == 200, r.text
    yaw, _, _ = await set_up(outbox, YAW)
    assert (await yaw.get(f"{AUTH}/me")).json()["staff_role"] == "finance"
    assert (await to_do(esi))["waiting"] == []
    [mine] = (await to_do(efua))["mine"]
    assert mine["status"] == "approved" and mine["colleague"] == "Yaw Mensah"

    asked, approved = await lines(db, Event.CHANGE_ASKED, Event.CHANGE_APPROVED)
    assert "Yaw Mensah" in asked.detail and "as finance" in asked.detail
    assert YAW not in asked.detail and REASON in asked.detail
    assert approved.about_user_id == await id_of("yaw")


async def test_nobody_adds_someone_alone(efua, esi, kojo):
    await ask_to_add(efua)
    change = (await to_do(efua))["mine"][0]["id"]
    assert (await approve(efua, change)).status_code == 409
    assert (await approve(esi, change, "000000")).status_code == 400
    # Compliance doesn't even see it
    assert (await to_do(kojo))["waiting"] == []
    assert (await approve(kojo, change)).status_code == 403
    assert (await refuse(kojo, change)).status_code == 403


async def test_who_cannot_be_added(efua, esi, ama, db):
    assert (await ask_to_add(efua, "ama@example.com")).status_code == 409
    assert (await ask_to_add(efua, "esi@example.com")).status_code == 409
    for wrong in (
        {"email": "nobody"},
        {"first_name": " "},
        {"last_name": "a\nb"},
        {"role": "owner"},
        {"reason": "  "},
    ):
        assert (await ask_to_add(efua, **wrong)).status_code == 422
    assert await lines(db, Event.CHANGE_ASKED) == []


async def test_an_email_that_joined_a_shop_meanwhile(efua, esi, outbox):
    await ask_to_add(efua)
    change = (await waiting_for(esi))["id"]
    await activated(outbox, YAW)
    code = esi[1].code(30)
    r = await approve(esi, change, code)
    assert r.status_code == 409 and "separate account" in r.text
    assert await role_of("yaw") is None
    # The code wasn't used up, and it can be refused
    assert (await refuse(esi, change)).status_code == 200


async def test_signing_up_and_being_approved_at_once(efua, esi):
    await ask_to_add(efua)
    change = (await waiting_for(esi))["id"]
    approved, _ = await asyncio.gather(approve(esi, change), sign_up(YAW))
    async with async_session() as session:
        in_shops = await session.exec(text("select count(*) from merchantmember"))
        members = in_shops.scalar_one()
    # One or the other, never both
    assert (await role_of("yaw") is not None) == (approved.status_code == 200)
    assert members == (0 if approved.status_code == 200 else 1)


async def test_asking_for_the_same_person_twice(efua, esi):
    assert (await ask_to_add(efua)).status_code == 202
    assert (await ask_to_add(esi)).status_code == 409
    assert (await ask_to_add(esi, "adwoa@example.com")).status_code == 202
    mine = (await to_do(efua))["mine"][0]["id"]
    assert (await take_back(efua, mine)).status_code == 200
    assert (await ask_to_add(esi)).status_code == 202


async def test_two_requests_for_one_person_at_once(efua, esi):
    done = await asyncio.gather(ask_to_add(efua), ask_to_add(esi))
    assert sorted(r.status_code for r in done) == [202, 409]


async def test_a_request_ends_after_7_days(efua, esi, monkeypatch):
    await ask_to_add(efua)
    change = (await waiting_for(esi))["id"]
    later = utc_now() + timedelta(days=7, seconds=1)
    monkeypatch.setattr(changes, "utc_now", lambda: later)
    assert (await to_do(esi))["waiting"] == []
    assert (await approve(esi, change)).status_code == 409


# Another role


async def test_a_changed_role_counts_from_the_next_request(efua, esi, kojo, shop, db):
    await pause(kojo, shop)
    await ask(kojo, shop)
    assert (await ask_role(efua, "kojo", "support")).status_code == 202
    assert (await pause(kojo, shop, "all")).status_code == 200  # not yet
    waiting = (await to_do(esi))["waiting"]
    [change] = [c for c in waiting if c["kind"] == "role"]
    assert change["colleague"] and change["old"] == {"role": "compliance"}
    assert (await approve(esi, change["id"])).status_code == 200

    # Still signed in, and compliance no more
    assert (await kojo[0].get(f"{AUTH}/me")).json()["staff_role"] == "support"
    assert (await pause(kojo, shop)).status_code == 403
    # What they asked for in the old role has ended
    assert (await to_do(esi))["waiting"] == []
    asked = (await lines(db, Event.CHANGE_ASKED))[-1]
    last = (await lines(db, Event.CHANGE_APPROVED))[-1]
    for line in (asked, last):
        assert line.detail.startswith("Role compliance to support. ")
    assert last.about_user_id == await id_of("kojo")


async def test_a_role_that_cannot_be_asked_for(efua, esi, kojo, shop):
    assert (await ask_role(efua, "kojo", "compliance")).status_code == 409
    assert (await ask_role(efua, "efua", "finance")).status_code == 409
    assert (await ask_role(efua, "ama", "finance")).status_code == 404
    nobody = f"{STAFF}/people/{uuid.uuid4()}/role"
    r = await efua[0].post(nobody, json={"role": "finance", "reason": REASON})
    assert r.status_code == 404
    assert (await ask_role(efua, "kojo", "finance")).status_code == 202
    assert (await ask_role(esi, "kojo", "support")).status_code == 409


async def test_a_role_that_changed_meanwhile(efua, esi, kojo):
    await ask_role(efua, "kojo", "support")
    change = (await waiting_for(esi))["id"]
    await add_staff("kojo@example.com", StaffRole.FINANCE, "Kojo", "Owusu")
    assert (await approve(esi, change)).status_code == 409
    assert await role_of("kojo") == StaffRole.FINANCE


# Removing someone


async def test_removing_someone(efua, esi, kojo, shop, db):
    await pause(kojo, shop)
    await ask(kojo, shop)
    await ask_role(esi, "kojo", "support")
    assert len((await to_do(efua))["waiting"]) == 2
    assert (await remove(efua, "kojo", "000000")).status_code == 400
    assert await signed_in(kojo)

    assert (await remove(efua, "kojo")).status_code == 200
    assert not await signed_in(kojo)
    assert (await kojo[0].post(f"{AUTH}/refresh")).status_code == 401
    # Their request ended, and the one about them
    assert (await to_do(efua))["waiting"] == []
    assert (await to_do(esi))["mine"][0]["status"] == "ended"
    people = (await efua[0].get(f"{STAFF}/people")).json()
    assert "kojo@example.com" not in {p["email"] for p in people}
    [line] = await lines(db, Event.STAFF_REMOVED)
    assert line.about_user_id == await id_of("kojo")
    assert line.user_id == await id_of("efua") and line.detail == "Was compliance"
    for table in (Authenticator, BackupCode):
        left = select(func.count()).where(col(table.user_id) == await id_of("kojo"))
        assert (await db.exec(left)).one() == 0
    assert (await remove(efua, "kojo", efua[1].code(60))).status_code == 404


async def test_someone_who_comes_back(efua, esi, kojo, shop, outbox):
    """As new: nothing from before counts"""
    await pause(kojo, shop)
    await ask(kojo, shop)
    await remove(efua, "kojo")
    assert (await ask_to_add(efua, "kojo@example.com", "compliance")).status_code == 202
    outbox.clear()
    change = await waiting_for(esi)
    assert (await approve(esi, change["id"])).status_code == 200
    r = await client("10.0.0.8").post(
        f"{AUTH}/login", json={"email": "kojo@example.com", "password": PASSWORD}
    )
    assert r.status_code == 401
    assert not await signed_in(kojo)
    assert (await to_do(efua))["waiting"] == []
    await client().post(
        f"{AUTH}/reset-password",
        json={"token": outbox[0].token, "new_password": PASSWORD},
    )
    again, _, _ = await set_up(outbox, "kojo@example.com", "10.0.0.8")
    assert (await again.get(f"{AUTH}/me")).json()["first_name"] == "Yaw"


# The last two admins


async def test_the_last_two_admins_stay(efua, esi, kojo):
    assert (await remove(efua, "esi")).status_code == 409
    assert (await remove(efua, "efua")).status_code == 409
    assert (await ask_role(efua, "esi", "support")).status_code == 409
    assert await signed_in(esi)
    # And the code still works
    assert (await remove(efua, "kojo")).status_code == 200


async def test_an_admin_who_never_signed_in_does_not_count(efua, esi, outbox):
    await hired(outbox, YAW, StaffRole.ADMIN)
    assert (await remove(efua, "esi")).status_code == 409
    assert (await remove(efua, "yaw")).status_code == 200


async def test_two_admins_remove_each_other_at_once(efua, esi, outbox):
    adwoa = await someone(outbox, "adwoa", StaffRole.ADMIN, "10.0.0.7")
    done = await asyncio.gather(
        remove(efua, "esi"), remove(esi, "adwoa"), remove(adwoa, "efua")
    )
    assert sorted(r.status_code for r in done)[0] == 200
    assert [r.status_code for r in done].count(200) == 1
    left = [await role_of(name) for name in ("efua", "esi", "adwoa")]
    assert left.count(StaffRole.ADMIN) == 2


async def test_a_role_and_a_removal_at_once(efua, esi, outbox):
    adwoa = await someone(outbox, "adwoa", StaffRole.ADMIN, "10.0.0.7")
    await ask_role(efua, "esi", "support")
    change = (await waiting_for(adwoa))["id"]
    done = await asyncio.gather(approve(adwoa, change), remove(esi, "efua"))
    assert [r.status_code for r in done].count(200) == 1
    left = [await role_of(name) for name in ("efua", "esi", "adwoa")]
    assert left.count(StaffRole.ADMIN) == 2


# Who may do this


@pytest.mark.parametrize("role", ["support", "compliance", "finance"])
async def test_only_admins(outbox, efua, role):
    who = await someone(outbox, "other", StaffRole(role), "10.0.0.7")
    for r in (
        await ask_to_add(who),
        await ask_role(who, "efua", "support"),
        await remove(who, "efua"),
    ):
        assert r.status_code == 403


async def test_for_shops_and_visitors_it_does_not_exist(ama, efua):
    for who, status in ((ama, 404), (client(), 401)):
        for path, body in (
            ("people", {"email": YAW}),
            (f"people/{await id_of('efua')}/role", {"role": "support"}),
            (f"people/{await id_of('efua')}/remove", {"code": "123456"}),
        ):
            assert (await who.post(f"{STAFF}/{path}", json=body)).status_code == status


# The command


async def test_the_command_stops_in_production_after_two_admins(
    outbox, db, monkeypatch
):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    for name in ("efua", "esi"):
        await add_staff(f"{name}@example.com", StaffRole.ADMIN, name, "Owusu")
    with pytest.raises(SystemExit, match="two admins"):
        await add_staff(YAW, StaffRole.SUPPORT, "Yaw", "Mensah")
    with pytest.raises(SystemExit, match="two admins"):
        await add_staff("esi@example.com", StaffRole.SUPPORT, "Esi", "Owusu")
    monkeypatch.setattr(settings, "ENVIRONMENT", "staging")
    await add_staff(YAW, StaffRole.SUPPORT, "Yaw", "Mensah")
    await add_staff(YAW, StaffRole.FINANCE, "Yaw", "Mensah")
    found = await lines(db, Event.STAFF_ADDED, Event.ROLE_CHANGED)
    assert [line.detail for line in found] == [
        "As admin",
        "As admin",
        "As support",
        "Role support to finance",
    ]
    assert {line.user_id for line in found} == {None}
