"""Staff sign in with their password and a code from an authenticator app"""

import asyncio
from datetime import timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlmodel import col, select

from backend.app.auth.models import AccountStatus, StaffRole, User, utc_now
from backend.app.core.config import settings
from backend.app.scripts.add_staff import add_staff
from backend.app.staff import service
from backend.app.staff.models import Activity, Authenticator, BackupCode, Event
from backend.tests.conftest import AUTH, PASSWORD, Phone, client, hired, log_in, set_up

EMAIL = "efua@example.com"


@pytest.fixture
async def efua(outbox):
    """Her browser, phone and backup codes, after her first sign-in"""
    await hired(outbox, EMAIL)
    return await set_up(outbox, EMAIL)


@pytest.fixture
def later(monkeypatch):
    """Lets time pass for the authenticator's codes"""

    def wait(seconds: int) -> None:
        monkeypatch.setattr(
            service, "utc_now", lambda: utc_now() + timedelta(seconds=seconds)
        )

    return wait


async def password(ip: str = "10.0.0.6"):
    """A browser where she typed the right password"""
    c = client(ip)
    r = await c.post(f"{AUTH}/login", json={"email": EMAIL, "password": PASSWORD})
    assert r.status_code == 200, r.text
    return c, r


def enter(c, code: str):
    return c.post(f"{AUTH}/login/authenticator", json={"code": code})


async def signed_in(c) -> bool:
    return (await c.get(f"{AUTH}/me")).status_code == 200


async def activity(db) -> list[str]:
    """Without how they were added"""
    rows = await db.exec(
        select(Activity.event)
        .where(Activity.event != Event.STAFF_ADDED)
        .order_by(col(Activity.id))
    )
    return list(rows)


# Setting up


async def test_the_first_sign_in_sets_up_the_app(outbox, db):
    await hired(outbox, EMAIL)
    c, r = await password()
    assert r.json()["next"] == "email_code"

    r = await c.post(
        f"{AUTH}/login/verify", json={"email": EMAIL, "otp": outbox[-1].code}
    )
    assert r.json()["next"] == "set_up"
    assert not await signed_in(c)

    r = await c.post(f"{AUTH}/authenticator")
    phone = Phone(r.json()["key"])
    assert r.json()["link"].startswith("otpauth://totp/")
    assert phone.key in r.json()["link"] and "efua%40example.com" in r.json()["link"]
    # Some apps show a + in the name as it is
    assert "issuer=NextGen%20Pay" in r.json()["link"]
    assert r.headers["cache-control"] == "no-store"
    assert not await signed_in(c)

    r = await c.post(f"{AUTH}/authenticator/confirm", json={"code": phone.code()})
    codes = r.json()["backup_codes"]
    assert len(set(codes)) == 10
    assert r.headers["cache-control"] == "no-store"
    assert (await c.get(f"{AUTH}/me")).json()["staff_role"] == "support"


async def test_a_password_alone_cannot_set_up_an_app(outbox):
    await hired(outbox, EMAIL)
    c, _ = await password()
    assert (await c.post(f"{AUTH}/authenticator")).status_code == 401
    r = await c.post(f"{AUTH}/authenticator/confirm", json={"code": "123456"})
    assert r.status_code == 401


async def test_a_wrong_first_code_does_not_finish(outbox):
    await hired(outbox, EMAIL)
    c, _ = await password()
    await c.post(f"{AUTH}/login/verify", json={"email": EMAIL, "otp": outbox[-1].code})
    phone = Phone((await c.post(f"{AUTH}/authenticator")).json()["key"])
    wrong = phone.code(later=600)
    r = await c.post(f"{AUTH}/authenticator/confirm", json={"code": wrong})
    assert r.status_code == 401 and not await signed_in(c)
    # And it isn't asked for at the next sign-in, because it was never finished
    assert (await password())[1].json()["next"] == "email_code"
    r = await c.post(f"{AUTH}/authenticator/confirm", json={"code": phone.code()})
    assert r.status_code == 200


async def test_starting_again_makes_the_first_key_useless(outbox):
    await hired(outbox, EMAIL)
    c, _ = await password()
    await c.post(f"{AUTH}/login/verify", json={"email": EMAIL, "otp": outbox[-1].code})
    old = Phone((await c.post(f"{AUTH}/authenticator")).json()["key"])
    new = Phone((await c.post(f"{AUTH}/authenticator")).json()["key"])
    confirm = f"{AUTH}/authenticator/confirm"
    assert (await c.post(confirm, json={"code": old.code()})).status_code == 401
    assert (await c.post(confirm, json={"code": new.code()})).status_code == 200


async def test_an_app_that_is_set_up_cannot_be_replaced(outbox):
    await hired(outbox, EMAIL)
    # Two browsers got this far
    browsers = []
    for ip in ("10.0.0.7", "10.0.0.8"):
        c, _ = await password(ip)
        otp = outbox[-1].code
        r = await c.post(f"{AUTH}/login/verify", json={"email": EMAIL, "otp": otp})
        assert r.json()["next"] == "set_up"
        browsers.append(c)
    first, second = browsers
    phone = Phone((await first.post(f"{AUTH}/authenticator")).json()["key"])
    confirm = f"{AUTH}/authenticator/confirm"
    assert (await first.post(confirm, json={"code": phone.code()})).status_code == 200

    assert (await second.post(f"{AUTH}/authenticator")).status_code == 409
    r = await second.post(confirm, json={"code": phone.code(later=30)})
    assert r.status_code == 409


async def test_an_emailed_code_from_before_is_not_enough(outbox):
    await hired(outbox, EMAIL)
    c, _ = await password()
    old = outbox[-1].code
    # It isn't used until the app is set up elsewhere, with a code of its own
    await set_up(outbox, EMAIL)
    r = await c.post(f"{AUTH}/login/verify", json={"email": EMAIL, "otp": old})
    assert r.status_code == 401 and not await signed_in(c)


async def test_secrets_are_not_readable_in_the_database(efua, db):
    _, phone, codes = efua
    saved = (await db.exec(select(Authenticator))).one()
    assert phone.key not in saved.secret
    hashes = (await db.exec(select(BackupCode.code_hash))).all()
    assert len(hashes) == 10
    assert not set(codes) & set(hashes)


# Signing in


async def test_signing_in_with_a_code(efua, outbox, later):
    _, phone, _ = efua
    outbox.clear()
    later(60)
    c, r = await password()
    assert r.json()["next"] == "authenticator" and not outbox
    assert not await signed_in(c)
    assert (await enter(c, phone.code(60))).status_code == 200
    assert await signed_in(c)


async def test_a_code_without_the_password_is_refused(efua):
    _, phone, _ = efua
    c = client()
    assert (await enter(c, phone.code(30))).status_code == 401
    assert not await signed_in(c)


async def test_a_code_works_once(efua, later):
    _, phone, _ = efua
    later(60)
    code = phone.code(60)
    first, _ = await password()
    second, _ = await password("10.0.0.7")
    replies = await asyncio.gather(enter(first, code), enter(second, code))
    assert sorted(r.status_code for r in replies) == [200, 401]


async def test_the_code_of_the_setup_cannot_be_used_again(efua, later):
    _, phone, _ = efua
    used = phone.code()
    c, _ = await password()
    assert (await enter(c, used)).status_code == 401


@pytest.mark.parametrize(
    "seconds,status", [(-90, 401), (-30, 200), (30, 200), (90, 401)]
)
async def test_a_clock_may_be_half_a_minute_off(efua, later, seconds, status):
    _, phone, _ = efua
    later(600)
    c, _ = await password()
    assert (await enter(c, phone.code(600 + seconds))).status_code == status


async def test_tries_are_limited_wherever_they_come_from(efua, later):
    _, phone, codes = efua
    later(600)
    for i in range(settings.STAFF_CODES_PER_PERSON):
        c, _ = await password(f"10.0.1.{i}")
        assert (await enter(c, phone.code(5000 + 60 * i))).status_code == 401
    c, _ = await password("10.0.2.1")
    assert (await enter(c, phone.code(600))).status_code == 429
    assert (await enter(c, codes[0])).status_code == 429


async def test_a_right_code_clears_the_tries(efua, later):
    _, phone, codes = efua
    later(600)
    for code in codes[:3]:
        c, _ = await password()
        for _ in range(settings.STAFF_CODES_PER_PERSON - 1):
            assert (await enter(c, "zzzz-zzzz")).status_code == 401
        assert (await enter(c, code)).status_code == 200


async def test_a_backup_code_works_once(efua):
    _, _, codes = efua
    c, _ = await password()
    # However it is typed
    assert (await enter(c, codes[0].upper().replace("-", " "))).status_code == 200
    assert await signed_in(c)
    again, _ = await password()
    assert (await enter(again, codes[0])).status_code == 401
    assert (await enter(again, codes[1])).status_code == 200


async def test_a_backup_code_is_for_one_person(efua, outbox):
    _, _, codes = efua
    await hired(outbox, "kojo@example.com")
    await set_up(outbox, "kojo@example.com", ip="10.0.0.9")
    c = client()
    await c.post(
        f"{AUTH}/login", json={"email": "kojo@example.com", "password": PASSWORD}
    )
    assert (await enter(c, codes[0])).status_code == 401


async def test_a_new_password_still_needs_the_app(efua, outbox, later):
    _, phone, _ = efua
    waiting, _ = await password()
    await client().post(f"{AUTH}/forgot-password", json={"email": EMAIL})
    r = await client().post(
        f"{AUTH}/reset-password",
        json={"token": outbox[-1].token, "new_password": "another-horse-2"},
    )
    assert r.status_code == 200
    later(60)
    # A sign-in that was half done with the old password can't be finished
    assert (await enter(waiting, phone.code(60))).status_code == 401

    c = client()
    r = await c.post(
        f"{AUTH}/login", json={"email": EMAIL, "password": "another-horse-2"}
    )
    assert r.json()["next"] == "authenticator"
    assert (await enter(c, phone.code(60))).status_code == 200


async def test_a_half_done_sign_in_ends(efua, monkeypatch, later):
    _, phone, _ = efua
    monkeypatch.setattr(settings, "STAFF_SIGN_IN_MINUTES", -1)
    c, _ = await password()
    later(60)
    assert (await enter(c, phone.code(60))).status_code == 401


@pytest.mark.parametrize(
    "change", [{"staff_role": None}, {"status": AccountStatus.LOCKED}]
)
async def test_someone_who_left_or_is_locked_cannot_finish(efua, db, later, change):
    _, phone, _ = efua
    c, _ = await password()
    user = (await db.exec(select(User))).one()
    for name, value in change.items():
        setattr(user, name, value)
    await db.commit()
    later(60)
    assert (await enter(c, phone.code(60))).status_code in (401, 403)
    assert not await signed_in(c)


# Becoming staff


async def test_an_open_session_does_not_become_a_staff_session(outbox, ama, db):
    await db.exec(text("delete from merchantmember"))
    await db.commit()
    waiting = client("10.0.0.7")
    await waiting.post(
        f"{AUTH}/login", json={"email": "ama@example.com", "password": PASSWORD}
    )
    otp = outbox[-1].code
    await add_staff("ama@example.com", StaffRole.ADMIN, "Ama", "Mensah")
    assert not await signed_in(ama)
    # Nor does a sign-in that had only begun, with the password from before
    r = await waiting.post(
        f"{AUTH}/login/verify", json={"email": "ama@example.com", "otp": otp}
    )
    assert r.status_code == 401 and not await signed_in(waiting)


async def test_a_changed_role_keeps_the_session(efua):
    c, _, _ = efua
    await add_staff(EMAIL, StaffRole.FINANCE, "Efua", "Owusu")
    assert (await c.get(f"{AUTH}/me")).json()["staff_role"] == "finance"


async def test_shops_sign_in_as_before(outbox, ama, db):
    c = await log_in(outbox, "ama@example.com")
    assert await signed_in(c)
    assert (await c.post(f"{AUTH}/authenticator")).status_code == 401
    assert await activity(db) == []


# The key in the settings


async def test_without_the_key_staff_are_told_and_shops_go_on(outbox, ama, monkeypatch):
    await hired(outbox, EMAIL)
    monkeypatch.setattr(settings, "ENCRYPTION_KEY", "")
    r = await client().post(
        f"{AUTH}/login", json={"email": EMAIL, "password": PASSWORD}
    )
    assert r.status_code == 503 and "ENCRYPTION_KEY" in r.text
    # Only for someone who knows the password
    r = await client().post(f"{AUTH}/login", json={"email": EMAIL, "password": "wrong"})
    assert r.status_code == 401
    assert await signed_in(await log_in(outbox, "ama@example.com"))


async def test_with_another_key_the_app_must_be_reset(efua, monkeypatch, later):
    _, phone, _ = efua
    later(60)
    c, _ = await password()
    monkeypatch.setattr(
        settings, "ENCRYPTION_KEY", "another-key-0000000000000000000000000"
    )
    r = await enter(c, phone.code(60))
    assert r.status_code == 503 and "reset" in r.text


# The activity log


async def test_signing_in_is_in_the_log(outbox, db, later):
    await hired(outbox, EMAIL)
    await client().post(f"{AUTH}/login", json={"email": EMAIL, "password": "wrong"})
    await password()
    wrong = {"email": EMAIL, "otp": "000000"}
    assert outbox[-1].code != wrong["otp"]
    await client().post(f"{AUTH}/login/verify", json=wrong)
    _, phone, codes = await set_up(outbox, EMAIL)
    later(60)
    c, _ = await password()
    await enter(c, "zzzz-zzzz")
    await enter(c, phone.code(60))
    c, _ = await password()
    await enter(c, codes[0])
    assert await activity(db) == [
        "password_failed",
        "code_failed",
        "authenticator_set_up",
        "code_failed",
        "signed_in",
        "signed_in_with_backup_code",
    ]
    user = (await db.exec(select(User))).one()
    # Nobody added them, but a command on the server
    assert set(await db.exec(select(Activity.user_id))) == {user.id, None}


async def test_nothing_happens_when_the_log_cannot_be_written(efua, db, later):
    _, phone, _ = efua
    c, _ = await password()
    later(60)
    await db.exec(text("alter table activity rename to activity_away"))
    await db.commit()
    try:
        assert (await enter(c, phone.code(60))).status_code == 500
        assert not await signed_in(c)
    finally:
        await db.exec(text("alter table activity_away rename to activity"))
        await db.commit()
    assert (await enter(c, phone.code(60))).status_code == 200


@pytest.mark.parametrize(
    "change",
    [
        "update activity set event = 'SIGNED_IN'",
        "delete from activity",
        "truncate activity",
        'delete from "user"',
    ],
)
async def test_the_log_cannot_be_changed(efua, db, change):
    with pytest.raises(DBAPIError):
        await db.exec(text(change))
    await db.rollback()
    assert await activity(db) == ["authenticator_set_up"]
