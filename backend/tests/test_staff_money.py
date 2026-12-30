"""Finance and admins keep the days without payouts, and see whether the money adds up"""

import asyncio
from datetime import date, timedelta
from unittest.mock import patch

import pytest
from sqlmodel import col, delete, func, select, update

from backend.app.auth.models import StaffRole, utc_now
from backend.app.moneycheck import service as moneycheck
from backend.app.payments.models import Payment
from backend.app.payouts import holidays, payday
from backend.app.payouts.models import Holiday, HolidayYear
from backend.app.scripts import holidays as command
from backend.app.staff.models import Activity
from backend.tests.conftest import client
from backend.tests.test_moneycheck import SIX, check_at, missing
from backend.tests.test_pausing import someone, to_do
from backend.tests.test_payments import later, pay
from backend.tests.test_payout_account import add as add_account
from backend.tests.test_payouts import MONDAY, at, next_payout, sell
from backend.tests.test_refunds import refund

HOLIDAYS = "/api/v1/staff/holidays"
CHECKS = "/api/v1/staff/money-checks"
DAY = timedelta(days=1)
TUESDAY = MONDAY + DAY


@pytest.fixture
async def abena(outbox):
    return await someone(outbox, "abena", StaffRole.FINANCE, "10.0.0.6")


@pytest.fixture
async def efua(outbox):
    return await someone(outbox, "efua", StaffRole.ADMIN, "10.0.0.9")


@pytest.fixture(autouse=True)
async def the_list(db):
    """It isn't emptied between tests, so it is put back"""
    before = [(h.day, h.name) for h in await db.exec(select(Holiday))]
    yield
    await db.rollback()
    await db.exec(delete(Holiday))
    db.add_all([Holiday(day=day, name=name) for day, name in before])
    await db.commit()


@pytest.fixture(autouse=True)
def today(monkeypatch):
    """Monday 11 January 2027 at noon, unless a test says otherwise"""

    def set_day(day: date, hour=12):
        monkeypatch.setattr(holidays, "utc_now", lambda: at(day, hour))

    set_day(MONDAY)
    return set_day


async def add(who, day: date | str, name="Election Day"):
    return await who[0].post(HOLIDAYS, json={"day": str(day), "name": name})


async def rename(who, day, name):
    return await who[0].post(f"{HOLIDAYS}/{day}/rename", json={"name": name})


async def remove(who, day):
    return await who[0].post(f"{HOLIDAYS}/{day}/remove")


async def the_year(who, year: int | None = None) -> dict:
    r = await who[0].get(HOLIDAYS, params={"year": year} if year else {})
    assert r.status_code == 200, r.text
    return r.json()


async def confirm(who, year: int, days: list[str] | None = None):
    if days is None:
        days = [day["day"] for day in (await the_year(who, year))["days"]]
    return await who[0].post(f"{HOLIDAYS}/years/{year}/confirm", json={"days": days})


async def log(db) -> list[tuple[str, str]]:
    lines = await db.exec(
        select(Activity.event, Activity.detail)
        .where(col(Activity.event).like("holiday%"))
        .order_by(col(Activity.id))
    )
    return [tuple(line) for line in lines]


# The list


async def test_the_holidays_of_a_year(abena):
    found = await the_year(abena)
    assert found["year"] == 2027 and found["confirmed_at"] is None
    assert len(found["days"]) == 14
    # The first two are over
    assert found["days"][1] == {
        "day": "2027-01-07",
        "name": "Constitution Day",
        "can_change": False,
    }
    assert found["days"][2]["can_change"] is True
    assert found["years"] == [2027, 2028, 2029]
    assert (found["first_change"], found["last_change"]) == ("2027-01-12", "2029-12-31")
    assert (await the_year(abena, 2028))["days"] == []


async def test_finance_adds_renames_and_removes(abena, db):
    day = "2027-10-13"
    assert (await add(abena, day)).status_code == 201
    assert (await add(abena, day, "Again")).status_code == 409
    assert (await rename(abena, day, "  Voting Day ")).status_code == 200
    names = {d["day"]: d["name"] for d in (await the_year(abena))["days"]}
    assert names[day] == "Voting Day"
    assert (await remove(abena, day)).status_code == 200
    for gone in (await remove(abena, day), await rename(abena, day, "Again")):
        assert gone.status_code == 404
    assert await log(db) == [
        ("holiday_added", "13 Oct 2027, Election Day"),
        ("holiday_renamed", "13 Oct 2027, Election Day to Voting Day"),
        ("holiday_removed", "13 Oct 2027, Voting Day"),
    ]


async def test_only_from_tomorrow_on(abena, db, today):
    """So a payout morning never changes while it runs"""
    today(date(2027, 1, 7), 0)
    for day in ("2027-01-06", "2027-01-07"):
        assert (await add(abena, day)).status_code == 409
        assert (await rename(abena, day, "Another")).status_code == 409
        assert (await remove(abena, day)).status_code == 409
    today(date(2027, 1, 6), 23)
    assert (await rename(abena, "2027-01-07", "Another")).status_code == 200
    assert (await add(abena, "2029-12-31")).status_code == 201
    assert (await add(abena, "2030-01-01")).status_code == 409  # a typing mistake
    assert len(await log(db)) == 2


@pytest.mark.parametrize("name", ["", " ", "x", "x" * 101, "a\nb", "a\x00b"])
async def test_a_name_that_is_none(abena, name):
    assert (await add(abena, TUESDAY, name)).status_code == 422
    assert (await rename(abena, "2027-07-01", name)).status_code == 422


async def test_the_same_day_twice_at_once(abena, efua, db):
    done = await asyncio.gather(add(abena, TUESDAY), add(efua, TUESDAY, "Other"))
    assert sorted(r.status_code for r in done) == [201, 409]
    assert len(await log(db)) == 1


async def test_shops_see_another_payday(ama, shop, outbox, abena, monkeypatch):
    await add_account(ama, shop, outbox)

    async def day() -> str:
        return (await next_payout(ama, shop, monkeypatch, at(MONDAY, 12)))["day"]

    # Today's payouts are out
    monkeypatch.setattr(payday, "utc_now", lambda: at(MONDAY, 7))
    await payday.pay_if_due()
    assert await day() == "2027-01-12"
    await add(abena, TUESDAY)
    assert await day() == "2027-01-13"
    await remove(abena, TUESDAY)
    assert await day() == "2027-01-12"


@pytest.mark.parametrize("role", [StaffRole.SUPPORT, StaffRole.COMPLIANCE])
async def test_other_roles_do_neither(outbox, role, db):
    other = await someone(outbox, "other", role, "10.0.0.7")
    assert (await other[0].get(HOLIDAYS)).status_code == 403
    assert (await other[0].get(CHECKS)).status_code == 403
    for r in (
        await add(other, TUESDAY),
        await rename(other, "2027-07-01", "Another"),
        await remove(other, "2027-07-01"),
        await confirm(other, 2027, []),
    ):
        assert r.status_code == 403
    found = await to_do(other)
    assert found["holidays"] is None and found["money"] == []
    assert await log(db) == []


async def test_a_shop_and_a_visitor_do_neither(ama, shop):
    for who, status in ((ama, 404), (client(), 401)):
        assert (await who.get(HOLIDAYS)).status_code == status
        assert (await who.get(CHECKS)).status_code == status
        assert (await add((who,), TUESDAY)).status_code == status
        assert (await confirm((who,), 2027, [])).status_code == status


# Expected, or confirmed


async def test_a_year_is_expected_until_it_is_confirmed(abena, efua, db):
    assert (await to_do(abena))["holidays"] == 2027
    r = await confirm(abena, 2027)
    assert r.status_code == 200, r.text
    found = await the_year(efua, 2027)
    assert found["confirmed_at"] and found["confirmed_by"] == "Efua Owusu"
    assert (await confirm(efua, 2027)).status_code == 409
    for who in (abena, efua):
        assert (await to_do(who))["holidays"] is None
    # It can still change, and stays confirmed
    assert (await add(efua, TUESDAY)).status_code == 201
    assert (await the_year(efua))["confirmed_at"] == found["confirmed_at"]
    assert [event for event, _ in await log(db)] == [
        "holidays_confirmed",
        "holiday_added",
    ]


async def test_a_list_that_changed_meanwhile_is_not_confirmed(abena, efua, db):
    seen = [day["day"] for day in (await the_year(abena))["days"]]
    await add(efua, TUESDAY)
    assert (await confirm(abena, 2027, seen)).status_code == 409
    assert (await db.exec(select(func.count()).select_from(HolidayYear))).one() == 0


async def test_years_that_cannot_be_confirmed(abena, today):
    assert (await confirm(abena, 2028)).status_code == 409  # empty
    assert (await confirm(abena, 2030, [])).status_code == 409
    today(date(2028, 1, 1))
    assert (await confirm(abena, 2027)).status_code == 409  # over
    for year in (0, 10_000):
        r = await abena[0].get(HOLIDAYS, params={"year": year})
        assert r.status_code == 422


async def test_next_year_is_on_the_list_from_november(abena, today):
    await confirm(abena, 2027)
    for day, year in (
        (date(2027, 10, 31), None),
        (date(2027, 11, 1), 2028),
        (date(2027, 12, 31), 2028),
        (date(2028, 1, 1), 2028),  # until it is confirmed
        (date(2028, 10, 31), 2028),
    ):
        today(day)
        assert (await to_do(abena))["holidays"] == year
        assert (await the_year(abena))["year"] == (year or 2027)


# The command


async def test_the_command_is_logged_as_made_on_the_server(db, efua, today):
    day = date(2027, 10, 13)
    await command.add(day, "Election Day")
    await command.add(day, "Voting Day")
    await command.remove(day)
    lines = (
        await db.exec(select(Activity).where(col(Activity.event).like("holiday_%")))
    ).all()
    assert [line.event for line in lines] == [
        "holiday_added",
        "holiday_renamed",
        "holiday_removed",
    ]
    assert {line.user_id for line in lines} == {None}
    with pytest.raises(SystemExit, match="tomorrow"):
        await command.add(MONDAY, "Too late")
    with pytest.raises(SystemExit):
        await command.add(day, "x" * 101)
    assert await db.get(Holiday, MONDAY) is None


# The daily money check


async def test_the_results_are_listed(ama, shop, db, abena):
    assert (await abena[0].get(CHECKS)).json() == {"checks": [], "next": None}
    await sell(ama, shop, db, 100_00)
    await check_at(SIX)
    await missing(db, 40_00)
    await check_at(SIX + DAY)
    found = (await abena[0].get(CHECKS)).json()
    assert found["next"] is None
    last, first = found["checks"]
    assert (first["day"], first["difference"]) == ("2027-01-11", 0)
    assert last["day"] == "2027-01-12" and last["simulated"] is True
    assert (last["held"], last["recorded"], last["difference"]) == (
        60_00,
        100_00,
        -40_00,
    )


async def test_older_results(db, abena, monkeypatch):
    monkeypatch.setattr(moneycheck, "DAYS_AT_ONCE", 2)
    for day in range(3):
        await check_at(SIX + day * DAY)
    page = (await abena[0].get(CHECKS)).json()
    assert [c["day"] for c in page["checks"]] == ["2027-01-13", "2027-01-12"]
    rest = (await abena[0].get(CHECKS, params={"before": page["next"]})).json()
    assert [c["day"] for c in rest["checks"]] == ["2027-01-11"]
    assert rest["next"] is None


async def test_a_difference_is_on_the_list_until_a_check_adds_up(
    ama, shop, outbox, db, abena, efua
):
    await add_account(ama, shop, outbox)
    await sell(ama, shop, db, 100_00, utc_now())
    await missing(db, 40_00)
    assert (await to_do(abena))["money"] == []  # not checked yet
    await check_at(SIX)
    for who in (abena, efua):
        [found] = (await to_do(who))["money"]
        assert found["check"]["difference"] == -40_00 and found["late"] == 0
    # It stops nothing
    assert len(await payday.pay_now()) == 1
    await missing(db, -40_00)
    await check_at(SIX + DAY)
    assert (await to_do(abena))["money"] == []


async def test_money_under_way_for_more_than_a_day(ama, shop, db, abena):
    sold = await sell(ama, shop, db)
    await refund(ama, shop, sold, 30_97)  # never answers
    await pay(ama, shop, 70_00)
    assert (await to_do(abena))["money"] == []
    started = utc_now() - DAY - timedelta(minutes=1)
    await db.exec(update(Payment).values(created_at=started))
    await db.commit()
    [found] = (await to_do(abena))["money"]
    assert (found["provider"], found["late"], found["check"]) == ("simulator", 1, None)
    assert found["simulated"] is True and found["late_since"]
    # As soon as it arrived
    await later(db, 10)
    assert (await to_do(abena))["money"] == []


async def test_a_provider_without_an_answer_keeps_its_last_result(ama, shop, db, abena):
    await sell(ama, shop, db)
    await missing(db, 40_00)
    await check_at(SIX)

    async def lost(*_):
        return None

    with patch.object(moneycheck, "compare", lost):
        await check_at(SIX + DAY)
    assert len((await to_do(abena))["money"]) == 1
