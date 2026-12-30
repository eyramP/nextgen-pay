"""Staff hear that something waits: a bell on every page, and one email in the morning"""
# Fixtures of other files are imported by name
# ruff: noqa: F401, F811

import asyncio
from datetime import date, timedelta
from unittest.mock import patch

import pytest
from sqlmodel import col, update

from backend.app.auth.models import AccountStatus, StaffRole, User, UserSession, utc_now
from backend.app.core.celery_app import celery_app
from backend.app.core.config import settings
from backend.app.core.emails import messages
from backend.app.moneycheck.models import MoneyCheck
from backend.app.payments.models import Payment, PaymentStatus
from backend.app.scripts.add_staff import add_staff
from backend.app.staff import morning
from backend.tests.conftest import client
from backend.tests.test_checking_businesses import approve as approve_papers
from backend.tests.test_checking_businesses import id_of_papers, sent
from backend.tests.test_checking_businesses import refuse as refuse_papers
from backend.tests.test_checking_payouts import (
    approve as approve_payout,
)
from backend.tests.test_checking_payouts import (
    limits,
    start,
    waiting,
)
from backend.tests.test_moneycheck import SIX, check_at, missing
from backend.tests.test_papers import send
from backend.tests.test_pausing import STAFF, ask, pause, someone
from backend.tests.test_payments import pay
from backend.tests.test_payout_account import add
from backend.tests.test_payouts import MONDAY, at, sell

BELL = f"{STAFF}/bell"
DAY = timedelta(days=1)


@pytest.fixture
async def kojo(outbox):
    """He works in compliance"""
    return await someone(outbox, "kojo", StaffRole.COMPLIANCE, "10.0.0.8")


@pytest.fixture
async def efua(outbox):
    return await someone(outbox, "efua", StaffRole.ADMIN, "10.0.0.9")


@pytest.fixture
async def abena(outbox):
    """She works in finance"""
    return await someone(outbox, "abena", StaffRole.FINANCE, "10.0.0.11")


@pytest.fixture
async def yaa(outbox):
    """In finance, too"""
    return await someone(outbox, "yaa", StaffRole.FINANCE, "10.0.0.12")


@pytest.fixture(autouse=True)
def no_holidays_to_confirm(monkeypatch):
    """Except in the test about them"""

    async def nothing(_):
        return None

    monkeypatch.setattr("backend.app.staff.to_do.to_confirm", nothing)


async def bell(who) -> list[dict]:
    r = await who[0].get(BELL)
    assert r.status_code == 200, r.text
    return r.json()["news"]


async def new(who) -> list[str]:
    return [line["title"] for line in await bell(who) if line["new"]]


async def see(who, ids: list[str] | None = None) -> None:
    """Opens the bell"""
    if ids is None:
        ids = [line["id"] for line in await bell(who)]
    r = await who[0].post(f"{BELL}/seen", json={"ids": ids})
    assert r.status_code == 200, r.text


async def role(email: str, role: StaffRole) -> None:
    """Changes the role of someone who works here"""
    await add_staff(email, role, "Efua", "Owusu")


# What it counts


async def test_it_counts_until_it_is_opened_on_any_device(abena, yaa, waiting):
    [line] = await bell(abena)
    assert line["new"] and line["simulated"]
    assert line["title"].startswith("Payout of GHS ")
    assert line["title"].endswith(" to Ama's Shop")
    assert line["path"] == f"/staff?show={waiting}"

    await see(abena)
    assert await new(abena) == []
    # It is still in the list, also in the one of a colleague, who hasn't looked
    assert len(await bell(abena)) == 1
    assert len(await new(yaa)) == 1


async def test_only_what_arrived_since(kojo, efua, sent, ama, shop):
    await see(efua)
    assert (await pause(kojo, shop)).status_code == 200
    assert (await ask(kojo, shop)).status_code == 201
    assert await new(efua) == ["Let Ama's Shop continue"]
    # Newest first
    assert [line["new"] for line in await bell(efua)] == [True, False]


async def test_what_came_while_it_was_opening_stays_new(kojo, efua, sent, shop):
    shown = [line["id"] for line in await bell(efua)]
    await pause(kojo, shop)
    await ask(kojo, shop)
    await see(efua, shown)
    assert await new(efua) == ["Let Ama's Shop continue"]


async def test_what_a_colleague_finished_no_longer_counts(kojo, efua, sent, db):
    assert await new(efua) == ["Business papers of Ama's Shop"]
    assert (await approve_papers(kojo, await id_of_papers(db))).status_code == 200
    assert await bell(efua) == []


async def test_papers_that_were_sent_again_are_new(kojo, efua, sent, ama, db):
    await see(efua)
    assert (await refuse_papers(kojo, await id_of_papers(db))).status_code == 200
    assert (await send(ama, sent, key="papers-key-2")).status_code == 201
    assert await new(efua) == ["Business papers of Ama's Shop"]


async def test_what_you_did_yourself_does_not_wait_for_you(
    abena, yaa, kojo, ama, shop, outbox, db
):
    await add(ama, shop, outbox)
    payout = await start(ama, shop, db, 400_00)
    assert (await approve_payout(abena, payout)).status_code == 200
    assert await bell(abena) == []
    assert len(await new(yaa)) == 1

    await pause(kojo, shop)
    await ask(kojo, shop)
    assert await bell(kojo) == []


async def test_the_role_now_decides(kojo, sent, efua, outbox):
    assert len(await new(kojo)) == 1
    await see(kojo)
    await role("kojo@example.com", StaffRole.SUPPORT)
    assert await bell(kojo) == []
    await role("kojo@example.com", StaffRole.COMPLIANCE)
    assert len(await bell(kojo)) == 1


async def test_something_that_waited_already_is_new_in_a_new_role(
    abena,
    kojo,
    sent,
    waiting,
):
    await see(abena)
    await role("abena@example.com", StaffRole.ADMIN)
    # It arrived earlier than she last looked, but not on her list
    assert await new(abena) == ["Business papers of Ama's Shop"]


async def test_what_came_back_is_new_again(abena, ama, shop, db):
    """The same difference, after a day on which it was gone"""
    await sell(ama, shop, db)
    await missing(db, 40_00)
    await check_at(SIX)
    assert await new(abena) == [
        "The simulator holds GHS 40.00 less than our ledger says"
    ]
    await see(abena)
    # Found again the next day, which is no news
    await check_at(SIX + DAY)
    assert await new(abena) == []

    await db.exec(update(MoneyCheck).values(held=MoneyCheck.recorded))
    await db.commit()
    assert await bell(abena) == []
    await check_at(SIX + 2 * DAY)
    assert len(await new(abena)) == 1


async def test_where_each_one_leads(efua, kojo, sent, shop, ama, db, monkeypatch):
    await sell(ama, shop, db)
    await missing(db, 40_00)
    await check_at(SIX)
    await pay(ama, shop, 70_00)
    await db.exec(
        update(Payment)
        .where(Payment.status == PaymentStatus.PENDING)
        .values(created_at=utc_now() - 2 * DAY)
    )
    await db.commit()
    await pause(kojo, shop)
    change = (await ask(kojo, shop)).json()["request"]["id"]

    async def next_year(_):
        return 2027

    monkeypatch.setattr("backend.app.staff.to_do.to_confirm", next_year)
    lines = {line["title"]: line["path"] for line in await bell(efua)}
    assert lines == {
        "The simulator holds GHS 40.00 less than our ledger says": "/staff/money",
        "The simulator hasn't said how 1 payment, refund or payout ended": (
            "/staff?show=late-simulator"
        ),
        "Let Ama's Shop continue": f"/staff?show={change}",
        "Business papers of Ama's Shop": f"/staff/shops/{shop.split('/')[-1]}",
        "Confirm the holidays of 2027": "/staff/holidays?year=2027",
    }


async def test_the_page_says_which_ones_it_shows(efua, sent):
    page = (await efua[0].get(f"{STAFF}/to-do")).json()
    assert page["ids"] == [line["id"] for line in await bell(efua)]
    await see(efua, page["ids"])
    assert await new(efua) == []


async def test_seeing_twice_or_something_else_is_no_problem(efua, abena, sent):
    ids = [line["id"] for line in await bell(efua)]
    await asyncio.gather(*(see(efua, ids) for _ in range(4)))
    await see(efua, [*ids, "something-else"])
    assert await new(efua) == []
    # What isn't on her list
    await see(abena, ids)
    assert await bell(abena) == []
    r = await efua[0].post(f"{BELL}/seen", json={"ids": ["x" * 101]})
    assert r.status_code == 422
    r = await efua[0].post(f"{BELL}/seen", json={"ids": ["x"] * 1001})
    assert r.status_code == 422


# Who may ask


async def test_only_staff(ama, outbox):
    support = await someone(outbox, "esi", StaffRole.SUPPORT, "10.0.0.6")
    assert await bell(support) == []
    for ask_it in (
        lambda c: c.get(BELL),
        lambda c: c.post(f"{BELL}/seen", json={"ids": []}),
    ):
        assert (await ask_it(ama)).status_code == 404
        assert (await ask_it(client())).status_code == 401


async def test_it_does_not_keep_someone_signed_in(efua, sent, db):
    used = utc_now() - timedelta(minutes=settings.STAFF_IDLE_MINUTES - 1)
    await db.exec(
        update(UserSession)
        .where(col(UserSession.used_at).is_not(None))
        .values(used_at=used)
    )
    await db.commit()
    await see(efua)
    left = (await efua[0].get(f"{STAFF}/session")).json()["seconds_left"]
    assert 0 < left <= 60

    await db.exec(
        update(UserSession)
        .where(col(UserSession.used_at).is_not(None))
        .values(used_at=used - timedelta(minutes=1))
    )
    await db.commit()
    assert (await efua[0].get(BELL)).status_code == 401
    assert (await efua[0].post("/api/v1/auth/refresh")).status_code == 401


# The email in the morning


async def morning_at(day: date, hour=8, minute=0) -> int:
    with patch.object(morning, "utc_now", lambda: at(day, hour, minute)):
        return await morning.email_if_due()


async def test_one_email_with_only_the_number(abena, yaa, kojo, sent, waiting, outbox):
    outbox.clear()
    assert await morning_at(MONDAY, 7, 59) == 0
    assert await morning_at(MONDAY) == 3
    assert sorted(email.to for email in outbox) == [
        "abena@example.com",
        "kojo@example.com",
        "yaa@example.com",
    ]
    for email in outbox:
        assert email.subject == "1 thing is waiting for you"
        assert "http://web.test/staff" in email.body
        assert "Ama" not in email.body and "GHS" not in email.body

    # However often it runs
    assert await morning_at(MONDAY, 8, 1) == await morning_at(MONDAY, 17) == 0
    assert len(outbox) == 3
    # It still waits the next day
    assert await morning_at(MONDAY + DAY) == 3


async def test_the_number_is_also_what_was_seen(efua, sent, waiting, outbox):
    await see(efua)
    outbox.clear()
    await morning_at(MONDAY)
    assert [email.subject for email in outbox] == ["2 things are waiting for you"]


async def test_no_email_when_nothing_waits(abena, kojo, sent, outbox):
    outbox.clear()
    assert await morning_at(MONDAY) == 1
    assert [email.to for email in outbox] == ["kojo@example.com"]


async def test_what_arrives_later_that_day_waits_for_the_next(
    kojo, ama, shop, outbox, db
):
    assert await morning_at(MONDAY) == 0
    assert (await send(ama, shop)).status_code == 201
    assert await morning_at(MONDAY, 11) == 0
    assert await morning_at(MONDAY + DAY) == 1


async def test_a_late_start_still_sends_it(kojo, sent, outbox):
    assert await morning_at(MONDAY, 10) == 1


async def test_only_on_working_days(kojo, efua, sent, outbox):
    assert await morning_at(MONDAY - DAY) == 0  # a Sunday
    assert await morning_at(date(2027, 3, 26)) == 0  # Good Friday


async def test_two_at_once_send_one(kojo, sent, outbox):
    outbox.clear()
    await asyncio.gather(*(morning_at(MONDAY) for _ in range(4)))
    assert len(outbox) == 1


async def test_not_to_those_who_left_or_can_not_sign_in(
    kojo, efua, abena, sent, outbox, db
):
    await role("abena@example.com", StaffRole.COMPLIANCE)
    await db.exec(
        update(User)
        .where(col(User.email) == "abena@example.com")
        .values(status=AccountStatus.LOCKED)
    )
    await db.exec(
        update(User)
        .where(col(User.email) == "kojo@example.com")
        .values(staff_role=None)
    )
    await db.commit()
    outbox.clear()
    await morning_at(MONDAY)
    assert [email.to for email in outbox] == ["efua@example.com"]


async def test_one_that_fails_does_not_stop_the_others(
    kojo,
    efua,
    sent,
    outbox,
    monkeypatch,
):
    outbox.clear()
    send_it = messages.send_to_do_email

    def broken(email: str, count: int):
        if email.startswith("kojo"):
            raise ConnectionError(email)
        send_it(email, count)

    monkeypatch.setattr(messages, "send_to_do_email", broken)
    assert await morning_at(MONDAY) == 1
    assert [email.to for email in outbox] == ["efua@example.com"]
    # Nobody gets two
    assert await morning_at(MONDAY, 9) == 0


async def test_what_was_gone_overnight_is_new_when_it_comes_back(abena, ama, shop, db):
    """Also when she had no page open in between"""
    await sell(ama, shop, db)
    await missing(db, 40_00)
    await check_at(SIX)
    await see(abena)
    await db.exec(update(MoneyCheck).values(held=MoneyCheck.recorded))
    await db.commit()
    await morning_at(MONDAY)
    await check_at(SIX + DAY)
    assert len(await new(abena)) == 1


def test_it_happens_by_itself():
    celery_app.loader.import_default_modules()
    job = celery_app.conf.beat_schedule["email-staff"]
    assert job["task"] in celery_app.tasks
