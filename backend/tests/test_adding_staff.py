"""Any admin adds and removes colleagues and changes roles, with a new code"""

import asyncio
import uuid

import pytest
from sqlalchemy import text
from sqlmodel import col, func, select

from backend.app.auth.models import StaffRole, User
from backend.app.core.config import settings
from backend.app.core.db import async_session
from backend.app.scripts.add_staff import add_staff
from backend.app.staff.models import (
    Activity,
    Authenticator,
    BackupCode,
    Event,
    StaffChange,
)
from backend.tests.conftest import (
    AUTH,
    PASSWORD,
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


async def add(who, email=YAW, role="support", **other):
    data = {"email": email, "first_name": "Yaw", "last_name": "Mensah"}
    data |= {"role": role, "reason": REASON, "code": who[1].code(30)}
    return await who[0].post(f"{STAFF}/people", json=data | other)


async def change_role(who, name: str, role: str, code: str | None = None):
    return await who[0].post(
        f"{STAFF}/people/{await id_of(name)}/role",
        json={"role": role, "reason": REASON, "code": code or who[1].code(30)},
    )


async def remove(who, name: str, code: str | None = None):
    return await who[0].post(
        f"{STAFF}/people/{await id_of(name)}/remove",
        json={"code": code or who[1].code(30)},
    )


async def signed_in(who) -> bool:
    return (await who[0].get(f"{AUTH}/me")).status_code == 200


async def lines(db, *events: Event) -> list[Activity]:
    found = await db.exec(
        select(Activity)
        .where(col(Activity.event).in_([event.value for event in events]))
        .order_by(col(Activity.id))
        .execution_options(populate_existing=True)
    )
    return list(found)


# Adding someone


async def test_a_new_colleague(efua, outbox, db):
    outbox.clear()
    r = await add(efua, "Yaw@Example.com", "finance")
    assert r.status_code == 201, r.text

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
    found = await to_do(efua)
    assert (found["waiting"], found["mine"]) == ([], [])

    [line] = await lines(db, Event.CHANGE_MADE)
    assert line.user_id == await id_of("efua")
    assert line.about_user_id == await id_of("yaw")
    assert "Yaw Mensah" in line.detail and "as finance" in line.detail
    assert YAW not in line.detail and REASON in line.detail


async def test_both_need_a_right_code(efua, kojo, outbox, db):
    outbox.clear()
    assert (await add(efua, code="")).status_code == 422
    assert (await add(efua, code="000000")).status_code == 400
    assert (await change_role(efua, "kojo", "admin", "000000")).status_code == 400
    assert await role_of("kojo") == StaffRole.COMPLIANCE
    assert not outbox and await lines(db, Event.CHANGE_MADE) == []
    # A right one counts once
    code = efua[1].code(30)
    assert (await add(efua, code=code)).status_code == 201
    assert (await change_role(efua, "kojo", "admin", code)).status_code == 400


async def test_who_cannot_be_added(efua, esi, ama, db):
    assert (await add(efua, "ama@example.com")).status_code == 409
    assert (await add(efua, "esi@example.com")).status_code == 409
    for wrong in (
        {"email": "nobody"},
        {"first_name": " "},
        {"last_name": "a\nb"},
        {"role": "owner"},
        {"reason": "  "},
    ):
        assert (await add(efua, **wrong)).status_code == 422
    assert await lines(db, Event.CHANGE_MADE) == []
    # None of it used up the code
    assert (await add(efua)).status_code == 201


async def test_signing_up_and_being_added_at_once(efua):
    added, _ = await asyncio.gather(add(efua), sign_up(YAW))
    async with async_session() as session:
        in_shops = await session.exec(text("select count(*) from merchantmember"))
        members = in_shops.scalar_one()
    # One or the other, never both
    assert (await role_of("yaw") is not None) == (added.status_code == 201)
    assert members == (0 if added.status_code == 201 else 1)


async def test_two_admins_add_the_same_person_at_once(efua, esi, outbox):
    outbox.clear()
    done = await asyncio.gather(add(efua), add(esi))
    assert sorted(r.status_code for r in done) == [201, 409]
    assert len(outbox) == 1


# Another role


async def test_a_changed_role_counts_from_the_next_request(efua, esi, kojo, shop, db):
    await pause(kojo, shop)
    await ask(kojo, shop)
    assert (await change_role(efua, "kojo", "support")).status_code == 200

    # Still signed in, and compliance no more
    assert (await kojo[0].get(f"{AUTH}/me")).json()["staff_role"] == "support"
    assert (await pause(kojo, shop, "all")).status_code == 403
    # What they asked for in the old role has ended
    assert (await to_do(esi))["waiting"] == []
    [line] = await lines(db, Event.CHANGE_MADE)
    assert line.detail == f"Role compliance to support. {REASON}"
    assert line.about_user_id == await id_of("kojo")


async def test_a_role_that_cannot_be_given(efua, kojo, shop):
    assert (await change_role(efua, "kojo", "compliance")).status_code == 409
    assert (await change_role(efua, "efua", "finance")).status_code == 409
    assert (await change_role(efua, "ama", "finance")).status_code == 404
    nobody = f"{STAFF}/people/{uuid.uuid4()}/role"
    body = {"role": "finance", "reason": REASON, "code": efua[1].code(30)}
    assert (await efua[0].post(nobody, json=body)).status_code == 404
    # None of it used up the code
    assert (await change_role(efua, "kojo", "finance")).status_code == 200


@pytest.mark.parametrize("kind", ["colleague", "role"])
async def test_a_request_from_when_admins_asked_each_other(efua, esi, kojo, db, kind):
    is_role = kind == "role"
    change = StaffChange(
        kind=kind,
        about_user_id=await id_of("kojo") if is_role else None,
        old={"role": "compliance"} if is_role else {},
        new={"role": "admin", "email": YAW, "first_name": "Yaw", "last_name": "Mensah"},
        reason=REASON,
        asked_by=await id_of("esi"),
    )
    id = str(change.id)
    db.add(change)
    await db.commit()
    assert (await to_do(efua))["waiting"] == []
    assert (await to_do(esi))["mine"][0]["status"] == "ended"
    assert (await approve(efua, id)).status_code == 409
    assert (await take_back(esi, id)).status_code == 409
    assert await role_of("kojo") == StaffRole.COMPLIANCE


# Removing someone


async def test_removing_someone(efua, esi, kojo, shop, db):
    await pause(kojo, shop)
    await ask(kojo, shop)
    assert len((await to_do(efua))["waiting"]) == 1
    assert (await remove(efua, "kojo", "000000")).status_code == 400
    assert await signed_in(kojo)

    assert (await remove(efua, "kojo")).status_code == 200
    assert not await signed_in(kojo)
    assert (await kojo[0].post(f"{AUTH}/refresh")).status_code == 401
    # Their request ended
    assert (await to_do(efua))["waiting"] == []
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
    outbox.clear()
    assert (await add(esi, "kojo@example.com", "compliance")).status_code == 201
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
    assert (await change_role(efua, "esi", "support")).status_code == 409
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
    done = await asyncio.gather(
        change_role(adwoa, "esi", "support"), remove(esi, "efua")
    )
    assert [r.status_code for r in done].count(200) == 1
    left = [await role_of(name) for name in ("efua", "esi", "adwoa")]
    assert left.count(StaffRole.ADMIN) == 2


# Who may do this


@pytest.mark.parametrize("role", ["support", "compliance", "finance"])
async def test_only_admins(outbox, efua, role):
    who = await someone(outbox, "other", StaffRole(role), "10.0.0.7")
    for r in (
        await add(who),
        await change_role(who, "efua", "support"),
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
