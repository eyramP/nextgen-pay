import asyncio

import pytest
from redis.asyncio import Redis
from sqlalchemy import text
from sqlmodel import select, update

from backend.app.auth.models import AccountStatus, User
from backend.app.auth.utils import hash_otp, otp_matches
from backend.app.core import rate_limit
from backend.app.merchants.models import (
    Merchant,
    MerchantKind,
    MerchantMember,
    MerchantRole,
)
from backend.tests.conftest import AUTH, PASSWORD, activated, client, log_in, sign_up

EMAIL = "ama@example.com"


async def wrong_login(email: str, ip: str):
    return await client(ip).post(
        f"{AUTH}/login", json={"email": email, "password": "wrong-password"}
    )


def verify(email: str, otp: str, ip: str):
    return client(ip).post(f"{AUTH}/login/verify", json={"email": email, "otp": otp})


# Sign-up


async def test_sign_up_makes_the_person_owner_of_their_business(ama):
    me = (await ama.get(f"{AUTH}/me")).json()
    assert me["email"] == EMAIL and me["staff_role"] is None
    assert [(m["business_name"], m["role"]) for m in me["merchants"]] == [
        ("Ama's Shop", "owner")
    ]


async def test_sign_up_ignores_roles_and_status(outbox, db):
    await client().post(
        f"{AUTH}/sign-up",
        json={
            "email": EMAIL,
            "password": PASSWORD,
            "first_name": "Ama",
            "last_name": "Mensah",
            "business_name": "Shop",
            "kind": "individual",
            "staff_role": "admin",
            "status": "active",
        },
    )
    user = (await db.exec(select(User))).one()
    assert user.staff_role is None and user.status == AccountStatus.PENDING


@pytest.mark.parametrize("kind", ["individual", "business"])
async def test_everyone_starts_with_the_same_limits(db, kind):
    r = await sign_up(
        EMAIL, kind=kind, payment_limit=10_000_00, daily_limit=100_000_00, fee_bps=0
    )
    assert r.status_code == 202
    merchant = (await db.exec(select(Merchant))).one()
    assert merchant.kind == MerchantKind(kind)
    assert (merchant.payment_limit, merchant.daily_limit) == (1_000_00, 5_000_00)
    assert merchant.fee_bps == 195


async def test_a_business_cannot_take_more_before_it_is_checked(outbox):
    await sign_up(EMAIL, kind="business")
    await client().post(f"{AUTH}/activate", json={"token": outbox[-1].token})
    ama = await log_in(outbox, EMAIL)
    shop = (await ama.get(f"{AUTH}/me")).json()["merchants"][0]["merchant_id"]
    order = {"amount": 1_000_01, "channel": "mtn", "customer_phone": "0244123456"}
    r = await ama.post(
        f"/api/v1/merchants/{shop}/payments",
        json=order,
        headers={"Idempotency-Key": "too-much-1"},
    )
    assert r.status_code == 422
    assert "GHS 1,000.00" in r.json()["detail"]["message"]


@pytest.mark.parametrize("kind", [None, "", "bank", "BUSINESS"])
async def test_sign_up_needs_a_known_kind(db, kind):
    assert (await sign_up(EMAIL, kind=kind)).status_code == 422
    assert (await db.scalar(text("select count(*) from merchant"))) == 0


async def test_sign_up_does_not_reveal_a_known_email(ama, outbox, db):
    known = await sign_up(EMAIL.upper(), ip="10.0.0.2")
    unknown = await sign_up("new@example.com", ip="10.0.0.2")
    assert (known.status_code, known.text) == (unknown.status_code, unknown.text)
    assert [e.subject for e in outbox[-2:]] == [
        "You already have an account",
        "Activate your account",
    ]
    assert (await db.scalar(text("select count(*) from merchant"))) == 2


async def test_same_email_signed_up_at_once_makes_one_account(db):
    replies = await asyncio.gather(
        *[sign_up(EMAIL, ip=f"10.0.1.{i}") for i in range(5)]
    )
    assert {r.status_code for r in replies} == {202}
    assert (await db.scalar(text('select count(*) from "user"'))) == 1
    assert (await db.scalar(text("select count(*) from merchant"))) == 1


async def test_cannot_sign_in_before_activation(outbox):
    await sign_up(EMAIL)
    r = await client().post(
        f"{AUTH}/login", json={"email": EMAIL, "password": PASSWORD}
    )
    assert r.status_code == 403


async def test_activation_link_cannot_unlock_a_locked_account(outbox, db):
    await sign_up(EMAIL)
    await db.exec(text("update \"user\" set status = 'LOCKED'"))
    await db.commit()
    await client().post(f"{AUTH}/activate", json={"token": outbox[-1].token})
    r = await client().post(
        f"{AUTH}/login", json={"email": EMAIL, "password": PASSWORD}
    )
    assert "locked" in r.json()["detail"]["message"]


async def test_tokens_only_work_for_their_own_purpose(ama, outbox):
    await client().post(f"{AUTH}/forgot-password", json={"email": EMAIL})
    reset = outbox[-1].token
    r = await client().post(f"{AUTH}/activate", json={"token": reset})
    assert r.status_code == 400
    r = await client().get(f"{AUTH}/me", headers={"cookie": f"access_token={reset}"})
    assert r.status_code == 401
    refresh = ama.cookies["refresh_token"]
    r = await client().get(f"{AUTH}/me", headers={"cookie": f"access_token={refresh}"})
    assert r.status_code == 401


# Guessing


async def test_known_and_unknown_emails_look_the_same(outbox):
    await activated(outbox, EMAIL)
    outbox.clear()
    known = [await wrong_login(EMAIL, "66.0.0.1") for _ in range(4)]
    unknown = [await wrong_login("nobody@example.com", "66.0.0.1") for _ in range(4)]
    assert [r.status_code for r in known] == [401, 401, 401, 429]
    assert [(r.status_code, r.text) for r in known] == [
        (r.status_code, r.text) for r in unknown
    ]
    assert int(known[3].headers["retry-after"]) > 0
    assert [e.to for e in outbox] == [EMAIL]


async def test_wrong_guesses_do_not_lock_out_the_owner(outbox):
    await activated(outbox, EMAIL)
    for _ in range(5):
        await wrong_login(EMAIL, "66.0.0.1")
    await log_in(outbox, EMAIL, ip="10.0.0.9")


async def test_one_address_cannot_try_many_accounts():
    codes = [
        (await wrong_login(f"x{i}@example.com", "66.0.0.1")).status_code
        for i in range(32)
    ]
    assert codes == [401] * 30 + [429] * 2


async def test_code_is_cancelled_after_wrong_guesses_from_many_addresses(outbox):
    await activated(outbox, EMAIL)
    await client().post(f"{AUTH}/login", json={"email": EMAIL, "password": PASSWORD})
    code = outbox[-1].code
    wrong = "000000" if code != "000000" else "111111"
    replies = await asyncio.gather(
        *[verify(EMAIL, wrong, f"77.0.0.{i}") for i in range(10)]
    )
    assert {r.status_code for r in replies} == {401}
    assert (await verify(EMAIL, code, "10.0.0.9")).status_code == 401


async def test_code_works_once_even_when_sent_several_times_at_once(outbox):
    await activated(outbox, EMAIL)
    await client().post(f"{AUTH}/login", json={"email": EMAIL, "password": PASSWORD})
    code = outbox[-1].code
    replies = await asyncio.gather(
        *[verify(EMAIL, code, f"78.0.0.{i}") for i in range(6)]
    )
    assert sorted(r.status_code for r in replies) == [200] + [401] * 5


async def test_codes_are_stored_hashed_and_tied_to_a_purpose(outbox, db):
    await activated(outbox, EMAIL)
    await client().post(f"{AUTH}/login", json={"email": EMAIL, "password": PASSWORD})
    user = (await db.exec(select(User))).one()
    assert len(user.otp_hash) == 64 and outbox[-1].code not in user.otp_hash
    login_hash = hash_otp("123456", user.id, "login")
    assert otp_matches("123456", login_hash, user.id, "login")
    assert not otp_matches("123456", login_hash, user.id, "payout")


async def test_sign_in_is_refused_when_redis_is_down(monkeypatch):
    down = Redis(host="127.0.0.1", port=1)
    monkeypatch.setattr(rate_limit, "redis_client", down)
    assert (await wrong_login(EMAIL, "66.0.0.1")).status_code == 503


# Sessions


async def test_logout_ends_that_device_only(ama, outbox):
    phone = await log_in(outbox, EMAIL, ip="10.0.0.2")
    stolen = {"cookie": "; ".join(f"{k}={v}" for k, v in ama.cookies.items())}
    await ama.post(f"{AUTH}/logout")
    assert not ama.cookies
    thief = client("10.0.0.3")
    assert (await thief.get(f"{AUTH}/me", headers=stolen)).status_code == 401
    assert (await thief.post(f"{AUTH}/refresh", headers=stolen)).status_code == 401
    assert (await phone.post(f"{AUTH}/refresh")).status_code == 200
    assert (await phone.get(f"{AUTH}/me")).status_code == 200


async def test_locking_an_account_stops_its_sessions(ama, db):
    await db.exec(text("update \"user\" set status = 'LOCKED'"))
    await db.commit()
    assert (await ama.get(f"{AUTH}/me")).status_code == 403
    assert (await ama.post(f"{AUTH}/refresh")).status_code == 403


async def test_reset_link_works_once_and_signs_out_every_device(ama, outbox):
    await client().post(f"{AUTH}/forgot-password", json={"email": EMAIL})
    token = outbox[-1].token
    replies = await asyncio.gather(
        *[
            client().post(
                f"{AUTH}/reset-password",
                json={"token": token, "new_password": f"new-password-{i}"},
            )
            for i in range(3)
        ]
    )
    assert sorted(r.status_code for r in replies) == [200, 400, 400]
    assert (await ama.get(f"{AUTH}/me")).status_code == 401
    assert (await ama.post(f"{AUTH}/refresh")).status_code == 401


@pytest.mark.parametrize("environment,secure", [("local", False), ("production", True)])
def test_cookies_are_secure_outside_local(environment, secure):
    from backend.app.core.config import Settings

    assert Settings(ENVIRONMENT=environment).COOKIE_SECURE is secure


async def test_session_cookies_cannot_be_read_by_scripts(outbox):
    await activated(outbox, EMAIL)
    c = client()
    await c.post(f"{AUTH}/login", json={"email": EMAIL, "password": PASSWORD})
    r = await c.post(
        f"{AUTH}/login/verify", json={"email": EMAIL, "otp": outbox[-1].code}
    )
    cookies = r.headers.get_list("set-cookie")
    assert len(cookies) == 2
    assert all("HttpOnly" in c and "SameSite=lax" in c for c in cookies)


async def test_me_says_what_each_role_may_do(ama, db):
    """The app hides what someone may not do, so it needs to know"""

    async def allowed(role):
        await db.exec(update(MerchantMember).values(role=role))
        await db.commit()
        return (await ama.get(f"{AUTH}/me")).json()["merchants"][0]["permissions"]

    assert "request_payment" in await allowed(MerchantRole.OWNER)
    assert "request_payment" in await allowed(MerchantRole.ADMIN)
    assert await allowed(MerchantRole.CASHIER) == ["request_payment", "view_payments"]
    assert await allowed(MerchantRole.DEVELOPER) == ["manage_api_keys", "view_payments"]
