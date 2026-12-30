"""Staff are signed out by themselves, admins help who lost a phone, and read the log"""

import asyncio
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import text
from sqlmodel import col, select

from backend.app.auth import service as auth
from backend.app.auth.models import StaffRole, User, utc_now
from backend.app.core.config import settings
from backend.app.core.db import async_session
from backend.app.scripts.add_staff import add_staff
from backend.app.scripts.reset_authenticator import reset_authenticator
from backend.app.staff import service, sessions
from backend.app.staff.models import Activity, Event
from backend.tests.conftest import AUTH, PASSWORD, client, hired, log_in, set_up

STAFF = "/api/v1/staff"
MINUTE = 60


@pytest.fixture
def clock(monkeypatch):
    """Moves the time on, in seconds from now"""

    def at(seconds: int) -> None:
        def now():
            return utc_now() + timedelta(seconds=seconds)

        for module in (service, sessions, auth):
            monkeypatch.setattr(module, "utc_now", now)

    return at


@pytest.fixture
async def admin(outbox):
    """Her browser, phone and backup codes"""
    await hired(outbox, "efua@example.com", StaffRole.ADMIN)
    return await set_up(outbox, "efua@example.com")


@pytest.fixture
async def kojo(outbox):
    await hired(outbox, "kojo@example.com")
    return await set_up(outbox, "kojo@example.com", ip="10.0.0.9")


async def id_of(email: str) -> uuid.UUID:
    async with async_session() as session:  # its own, for tests that do two at once
        return (await session.exec(select(User.id).where(User.email == email))).one()


async def signed_in(c) -> bool:
    return (await c.get(f"{AUTH}/me")).status_code == 200


# Signing out by itself


async def test_without_use_the_session_ends_after_30_minutes(kojo, clock):
    c, _, _ = kojo
    clock(29 * MINUTE)
    assert await signed_in(c)
    clock(30 * MINUTE + 5)
    assert not await signed_in(c)
    # Nor does the refresh cookie open it again
    assert (await c.post(f"{AUTH}/refresh")).status_code == 401


async def test_what_the_page_asks_by_itself_is_not_use(kojo, clock):
    c, _, _ = kojo
    for minutes in range(5, 30, 5):
        clock(minutes * MINUTE)
        assert await signed_in(c)
        assert (await c.post(f"{AUTH}/refresh")).status_code == 200
        assert (await c.get(f"{STAFF}/session")).status_code == 200
    clock(30 * MINUTE + 5)
    assert not await signed_in(c)


async def test_use_starts_the_30_minutes_again(kojo, clock):
    c, _, _ = kojo
    clock(25 * MINUTE)
    r = await c.post(f"{STAFF}/session/used")
    assert r.json()["can_stay"] and 1790 <= r.json()["seconds_left"] <= 1800
    clock(50 * MINUTE)
    left = (await c.get(f"{STAFF}/session")).json()["seconds_left"]
    assert 295 <= left <= 300
    clock(56 * MINUTE)
    # Too late to go on
    assert (await c.post(f"{STAFF}/session/used")).status_code == 401
    assert not await signed_in(c)


async def test_after_12_hours_it_ends_however_busy(kojo, clock):
    c, _, _ = kojo
    for half_hours in range(1, 29):
        clock(half_hours * 25 * MINUTE)
        assert (await c.post(f"{STAFF}/session/used")).status_code == 200
    clock(12 * 60 * MINUTE - 100)
    r = (await c.post(f"{STAFF}/session/used")).json()
    assert r["seconds_left"] <= 100 and not r["can_stay"]
    clock(12 * 60 * MINUTE + 5)
    assert not await signed_in(c)


async def test_each_device_has_its_own_time(kojo, clock):
    first, phone, _ = kojo
    clock(20 * MINUTE)
    second = client("10.0.0.9")
    await second.post(
        f"{AUTH}/login", json={"email": "kojo@example.com", "password": PASSWORD}
    )
    r = await second.post(
        f"{AUTH}/login/authenticator", json={"code": phone.code(20 * MINUTE)}
    )
    assert r.status_code == 200
    clock(31 * MINUTE)
    assert not await signed_in(first)
    assert await signed_in(second)


async def test_shops_stay_signed_in(ama, clock):
    clock(24 * 60 * MINUTE)
    assert (await ama.post(f"{AUTH}/refresh")).status_code == 200
    # And for them there is nothing here
    assert (await ama.get(f"{STAFF}/session")).status_code == 404
    assert (await ama.post(f"{STAFF}/session/used")).status_code == 404


async def test_a_session_from_before_someone_joined_us_never_counts(ama, db):
    await db.exec(text("delete from merchantmember"))
    # Whatever gave them the role
    await db.exec(text("update \"user\" set staff_role = 'ADMIN'"))
    await db.commit()
    assert not await signed_in(ama)


# Our staff


async def test_admins_see_who_works_here(admin, kojo, outbox, ama):
    c, _, _ = admin
    await hired(outbox, "yaw@example.com", StaffRole.FINANCE)
    people = (await c.get(f"{STAFF}/people")).json()
    assert [(p["email"], p["role"], p["has_authenticator"]) for p in people] == [
        ("efua@example.com", "admin", True),
        ("kojo@example.com", "support", True),
        ("yaw@example.com", "finance", False),
    ]
    assert set(people[0]) == {"id", "name", "email", "role", "has_authenticator"}


@pytest.mark.parametrize(
    "role", [StaffRole.SUPPORT, StaffRole.COMPLIANCE, StaffRole.FINANCE]
)
async def test_only_admins(kojo, admin, role):
    c, phone, _ = kojo
    await add_staff("kojo@example.com", role, "Kojo", "Boateng")
    reset = f"{STAFF}/people/{await id_of('efua@example.com')}/authenticator/reset"
    for r in (
        await c.get(f"{STAFF}/people"),
        await c.get(f"{STAFF}/activity"),
        await c.post(reset, json={"code": phone.code(30)}),
    ):
        assert r.status_code == 403 and "role" in r.text
    assert await signed_in(admin[0])


async def test_for_a_shop_none_of_it_exists(ama):
    id = await id_of("ama@example.com")
    for r in (
        await ama.get(f"{STAFF}/people"),
        await ama.get(f"{STAFF}/activity"),
        await ama.post(
            f"{STAFF}/people/{id}/authenticator/reset", json={"code": "123456"}
        ),
    ):
        assert r.status_code == 404
    assert (await client().get(f"{STAFF}/activity")).status_code == 401


# A lost phone


async def reset(admin, code: str, email: str = "kojo@example.com"):
    url = f"{STAFF}/people/{await id_of(email)}/authenticator/reset"
    return await admin[0].post(url, json={"code": code})


async def test_an_admin_resets_a_lost_phone(admin, kojo, outbox):
    outbox.clear()
    assert (await reset(admin, admin[1].code(30))).status_code == 200

    # They are signed out, and told
    assert not await signed_in(kojo[0])
    assert [m.to for m in outbox] == ["kojo@example.com"]
    assert "authenticator" in outbox[0].subject
    assert "Efua Owusu" in outbox[0].body and "help@example.com" in outbox[0].body

    # The old phone and codes are useless, and they set it up again
    c, phone, codes = await set_up(outbox, "kojo@example.com", ip="10.0.0.9")
    assert phone.key != kojo[1].key and not set(codes) & set(kojo[2])
    assert await signed_in(c)
    lost = client("10.0.0.9")
    await lost.post(
        f"{AUTH}/login", json={"email": "kojo@example.com", "password": PASSWORD}
    )
    r = await lost.post(f"{AUTH}/login/authenticator", json={"code": kojo[2][0]})
    assert r.status_code == 401
    # The admin goes on
    assert await signed_in(admin[0])


async def test_it_needs_a_new_code_of_the_admin(admin, kojo, outbox):
    outbox.clear()
    used = admin[1].code()  # by setting it up
    for code in (used, "000000", admin[2][0], kojo[1].code(30)):
        assert (await reset(admin, code)).status_code == 400
    assert await signed_in(kojo[0]) and not outbox
    # Still a good backup code for signing in
    c = client("10.0.0.6")
    await c.post(
        f"{AUTH}/login", json={"email": "efua@example.com", "password": PASSWORD}
    )
    # A right one clears the wrong tries
    assert (await reset(admin, admin[1].code(30))).status_code == 200
    r = await c.post(f"{AUTH}/login/authenticator", json={"code": admin[2][0]})
    assert r.status_code == 200


async def test_a_code_counts_for_one_action(admin, kojo, outbox):
    await hired(outbox, "yaw@example.com")
    await set_up(outbox, "yaw@example.com", ip="10.0.0.10")
    code = admin[1].code(30)
    replies = await asyncio.gather(
        reset(admin, code),
        reset(admin, code, "yaw@example.com"),
    )
    assert sorted(r.status_code for r in replies) == [200, 400]


async def test_tries_are_limited(admin, kojo):
    for _ in range(settings.STAFF_CODES_PER_PERSON):
        assert (await reset(admin, "000000")).status_code == 400
    assert (await reset(admin, admin[1].code(30))).status_code == 429


async def test_not_your_own(admin):
    r = await reset(admin, admin[1].code(30), "efua@example.com")
    assert r.status_code == 409 and "another admin" in r.text
    assert await signed_in(admin[0])


async def test_who_can_be_reset(admin, ama, outbox):
    code = admin[1].code(30)
    # Someone in a shop looks like nobody
    r = await reset(admin, code, "ama@example.com")
    nobody = f"{STAFF}/people/{uuid.uuid4()}/authenticator/reset"
    missing = await admin[0].post(nobody, json={"code": code})
    assert r.status_code == missing.status_code == 404 and r.text == missing.text
    await hired(outbox, "yaw@example.com")
    r = await reset(admin, code, "yaw@example.com")
    assert r.status_code == 409
    # None of these used up the code
    assert (await admin[0].get(f"{STAFF}/people")).status_code == 200


async def test_two_admins_reset_each_other_at_once(admin, outbox):
    await hired(outbox, "kojo@example.com", StaffRole.ADMIN)
    kojo = await set_up(outbox, "kojo@example.com", ip="10.0.0.9")
    replies = await asyncio.gather(
        reset(admin, admin[1].code(30)),
        reset(kojo, kojo[1].code(30), "efua@example.com"),
    )
    # Whoever was first signed the other out
    assert sorted(r.status_code for r in replies) == [200, 401]


async def test_the_command_on_the_server(admin, db, outbox):
    outbox.clear()
    await reset_authenticator("Efua@example.com")
    assert not await signed_in(admin[0])
    assert outbox[-1].to == "efua@example.com" and "on the server" in outbox[-1].body
    last = (await db.exec(select(Activity).order_by(col(Activity.id).desc()))).first()
    assert (last.event, last.user_id) == (Event.AUTHENTICATOR_RESET, None)
    assert last.about_user_id == await id_of("efua@example.com")
    await set_up(outbox, "efua@example.com")


async def test_the_command_only_knows_staff(ama):
    with pytest.raises(SystemExit):
        await reset_authenticator("ama@example.com")
    with pytest.raises(SystemExit):
        await reset_authenticator("nobody@example.com")


# The activity log


async def lines(admin, **filters):
    r = await admin[0].get(f"{STAFF}/activity", params=filters)
    assert r.status_code == 200, r.text
    return r.json()


async def test_an_admin_reads_who_did_what(admin, kojo):
    await reset(admin, admin[1].code(30))
    page = await lines(admin)
    assert [(x["event"], x["by"], x["about"]) for x in page["lines"]] == [
        ("authenticator_reset", "Efua Owusu", "Efua Owusu"),
        ("authenticator_set_up", "Efua Owusu", None),
        ("staff_added", None, "Efua Owusu"),
        ("authenticator_set_up", "Efua Owusu", None),
        ("staff_added", None, "Efua Owusu"),
    ]
    assert page["next"] is None
    assert set(page["lines"][0]) == {
        "id",
        "at",
        "event",
        "by",
        "about",
        "shop",
        "detail",
    }


async def test_filtering_the_log(admin, kojo, outbox):
    await reset(admin, admin[1].code(30))
    efua, his = (
        await id_of("efua@example.com"),
        await id_of("kojo@example.com"),
    )
    events = [x["event"] for x in (await lines(admin, person=str(his)))["lines"]]
    # What he did, and what was done about him
    assert events == ["authenticator_reset", "authenticator_set_up", "staff_added"]
    assert len((await lines(admin, person=str(efua)))["lines"]) == 3
    only = await lines(admin, event="authenticator_reset")
    assert len(only["lines"]) == 1

    today = utc_now().date()
    yesterday, tomorrow = today - timedelta(days=1), today + timedelta(days=1)
    for first, last, found in [
        (today, today, 5),
        (None, yesterday, 0),
        (tomorrow, None, 0),
        (yesterday, tomorrow, 5),
    ]:
        days = {"first_day": first, "last_day": last}
        page = await lines(admin, **{k: str(v) for k, v in days.items() if v})
        assert len(page["lines"]) == found, (first, last)
    # The last day there is
    assert len((await lines(admin, last_day="9999-12-31"))["lines"]) == 5
    for wrong in (
        {"event": "nothing"},
        {"person": "x"},
        {"first_day": "soon"},
        {"before": 2**63},
    ):
        r = await admin[0].get(f"{STAFF}/activity", params=wrong)
        assert r.status_code == 422


async def test_25_at_a_time(admin, db):
    id = await id_of("efua@example.com")
    for _ in range(58):
        db.add(Activity(user_id=id, event=Event.CODE_FAILED))
        await db.flush()
    await db.commit()
    seen, before = [], None
    for expected in (25, 25, 10):
        page = await lines(admin, **({"before": before} if before else {}))
        assert len(page["lines"]) == expected
        seen += [x["id"] for x in page["lines"]]
        before = page["next"]
        # New ones don't move the rest
        db.add(Activity(user_id=id, event=Event.SIGNED_IN))
        await db.commit()
    assert before is None
    assert len(set(seen)) == 60 and seen == sorted(seen, reverse=True)


async def test_what_the_server_did_has_no_name(admin, kojo):
    await reset_authenticator("kojo@example.com")
    first = (await lines(admin))["lines"][0]
    assert (first["by"], first["about"]) == (None, "Efua Owusu")


async def test_shops_are_never_signed_out_by_a_reset(admin, kojo, ama, outbox):
    await reset(admin, admin[1].code(30))
    assert await signed_in(ama)
    assert await signed_in(await log_in(outbox, "ama@example.com"))
