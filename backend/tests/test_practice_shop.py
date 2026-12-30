"""One command gives a demo something to show, and touches no other shop"""

import asyncio
from datetime import timedelta

import pytest
from sqlmodel import col, func, select

from backend.app.auth.models import StaffRole, User, utc_now
from backend.app.core.config import settings
from backend.app.ledger.models import LedgerTransaction
from backend.app.merchants.models import Merchant, MerchantKind, Paused
from backend.app.notifications.models import NewsItem
from backend.app.payments import service as payments
from backend.app.payments.models import Payment, PaymentStatus, Refund
from backend.app.payouts.models import Payout, PayoutAccount, PayoutStatus
from backend.app.scripts import practice_shop
from backend.app.staff.models import Activity
from backend.tests.conftest import AUTH, PASSWORD, client, log_in, sign_up
from backend.tests.test_checking_businesses import approve as approve_papers
from backend.tests.test_checking_businesses import refuse as refuse_papers
from backend.tests.test_checking_payouts import (
    approve,
    forget_last_code,
    refuse,
)
from backend.tests.test_moneycheck import compare
from backend.tests.test_papers import file_of, papers
from backend.tests.test_pausing import someone, to_do
from backend.tests.test_payout_account import add
from backend.tests.test_payouts import arrive, sell, totals

STAFF = "/api/v1/staff"


@pytest.fixture(autouse=True)
def as_in_the_settings(monkeypatch):
    """New shops are partly held, unlike in other tests"""
    monkeypatch.setattr(settings, "HOLD_PERCENT", 10)


@pytest.fixture(autouse=True)
def short(monkeypatch, request):
    """Two weeks instead of six are faster, and do for most tests"""
    if "six_weeks" not in request.fixturenames:
        monkeypatch.setattr(practice_shop, "DAYS", 14)


@pytest.fixture
def six_weeks():
    """As people get it"""


@pytest.fixture
async def efua(outbox):
    return await someone(outbox, "efua", StaffRole.ADMIN, "10.0.0.9")


async def count(db, table, *where) -> int:
    query = select(func.count()).select_from(table).where(*where)
    return (await db.exec(query)).one()


async def adds_up(db) -> None:
    await totals(db)  # to zero
    found = await compare()
    assert (found.difference, found.under_way, found.late) == (0, 0, 0)


async def waiting(who) -> tuple[dict, dict]:
    """The payout and the business, and nothing else"""
    todo = await to_do(who)
    [payout], [business] = todo["payouts"], todo["businesses"]
    assert payout["shop"]["business_name"] == practice_shop.NAME
    assert business["shop"]["business_name"] == practice_shop.NAME
    return payout, business


async def test_something_to_show(six_weeks, efua, db, outbox, capsys):
    outbox.clear()
    await practice_shop.main()
    assert "simulated" in capsys.readouterr().out
    assert not outbox

    payout, business = await waiting(efua)
    assert payout["amount"] > 20_000_00
    assert payout["simulated"] is True
    assert payout["account"]["number"] == "024 ••• 0000"
    assert "simulated" in payout["shop"]["business_name"]
    await adds_up(db)

    [shop] = (await db.exec(select(Merchant))).all()
    weeks_ago = utc_now() - timedelta(weeks=5)
    assert await count(db, Payment, Payment.created_at < weeks_ago) > 10
    assert await count(db, Payment, Payment.status == PaymentStatus.FAILED) > 3
    assert await count(db, Refund) > 3
    paid = (
        await db.exec(select(Payout).where(Payout.status == PayoutStatus.PAID))
    ).all()
    assert len(paid) > 15
    assert all(p.payday.weekday() < 5 and p.completed_at < utc_now() for p in paid)
    # As for any new shop, a part waited and went out later
    assert any(p.held_back for p in paid) and any(p.released for p in paid)
    assert not any((p.payday.month, p.payday.day) == (12, 25) for p in paid)
    phones = set((await db.exec(select(Payment.customer_phone))).all()) - {None}
    assert phones and all(p[5:8] == "000" for p in phones)
    # Earlier days are no news
    assert await count(db, NewsItem) < 10

    seen = await papers(efua, f"/api/v1/merchants/{shop.id}")
    assert seen["status"] == "waiting"
    assert seen["details"]["registration_number"] == practice_shop.REGISTRATION_NUMBER
    file = await efua[0].get(file_of(seen["details"]))
    assert file.content.startswith(b"%PDF-") and b"Made up" in file.content


async def test_both_can_be_approved_and_then_it_fills_again(efua, db):
    await practice_shop.main()
    payout, business = await waiting(efua)
    assert (await approve(efua, payout["id"])).status_code == 200
    await forget_last_code(db)
    assert (await approve_papers(efua, business["id"])).status_code == 200
    await arrive(db, utc_now())
    await adds_up(db)
    todo = await to_do(efua)
    assert (todo["payouts"], todo["businesses"]) == ([], [])

    await practice_shop.main()
    again, _ = await waiting(efua)
    assert again["id"] != payout["id"] and again["amount"] > 20_000_00
    db.expire_all()
    [shop] = (await db.exec(select(Merchant))).all()
    assert shop.kind == MerchantKind.INDIVIDUAL
    await adds_up(db)


async def test_after_both_were_refused(efua, db):
    await practice_shop.main()
    payout, business = await waiting(efua)
    assert (await refuse(efua, payout["id"])).status_code == 200
    assert (await refuse_papers(efua, business["id"])).status_code == 200

    await practice_shop.main()
    again, _ = await waiting(efua)
    # The money that came back, not a second order on top of it
    assert again["amount"] == payout["amount"]
    db.expire_all()
    [shop] = (await db.exec(select(Merchant))).all()
    assert shop.paused == Paused.NOTHING
    await adds_up(db)


async def test_twice_changes_nothing_that_still_waits(efua, db):
    await practice_shop.main()
    before = await waiting(efua), await count(db, LedgerTransaction)
    await practice_shop.main()
    assert (await waiting(efua), await count(db, LedgerTransaction)) == before


async def test_two_at_once_make_one_shop(efua, db):
    async def told_to_wait() -> bool:
        try:
            await practice_shop.main()
        except SystemExit as e:
            return "try again" in str(e)
        return False

    done = await asyncio.gather(told_to_wait(), told_to_wait())
    assert sorted(done) == [False, True]
    assert await count(db, Merchant) == 1
    await waiting(efua)
    await adds_up(db)


async def test_later_it_fills_the_days_since(efua, db, monkeypatch):
    with monkeypatch.context() as earlier:
        then = utc_now() - timedelta(days=10)
        earlier.setattr(practice_shop, "utc_now", lambda: then)
        await practice_shop.main()
    last = Payment.created_at >= utc_now() - timedelta(days=8)
    assert await count(db, Payment, last) == 0
    await practice_shop.main()
    assert await count(db, Payment, last) > 20
    await waiting(efua)
    await adds_up(db)


async def test_a_morning_with_too_little_to_pay_out(efua, db, monkeypatch):
    """Its sales wait for a later morning"""
    monkeypatch.setattr(settings, "SMALLEST_PAYOUT", 2_000_00)
    await practice_shop.main()
    await waiting(efua)
    await adds_up(db)
    for payout in (await db.exec(select(Payout))).all():
        covered = await db.exec(
            select(func.sum(Payment.amount)).where(Payment.payout_id == payout.id)
        )
        assert covered.one() == payout.sales


async def test_an_account_that_stopped_works_again(efua, db):
    await practice_shop.main()
    payout, _ = await waiting(efua)
    await refuse(efua, payout["id"])
    account = (await db.exec(select(PayoutAccount))).one()
    account.stopped_at = utc_now()
    await db.commit()
    await practice_shop.main()
    await waiting(efua)


async def test_no_other_shop_changes(ama, shop, efua, outbox, db):
    await add(ama, shop, outbox)
    sold = await sell(ama, shop, db)
    payment = (await ama.get(f"{shop}/payments/{sold}")).json()
    home = (await ama.get(f"{shop}/home")).json()
    await practice_shop.main()
    assert (await ama.get(f"{shop}/payments/{sold}")).json() == payment
    assert (await ama.get(f"{shop}/home")).json() == home
    assert (await ama.get(f"{shop}/payouts")).json()["payouts"] == []


async def test_someone_elses_account_is_never_used(db):
    await sign_up(practice_shop.EMAIL)
    with pytest.raises(SystemExit, match="already"):
        await practice_shop.main()
    assert await count(db, Merchant) == 1
    assert await count(db, Payment) == 0


async def test_never_half(db, monkeypatch):
    async def broken(*_, **__):
        raise RuntimeError("stopped")

    monkeypatch.setattr(practice_shop.papers, "send", broken)
    with pytest.raises(RuntimeError):
        await practice_shop.main()
    for table in (User, Merchant, Payment, LedgerTransaction, Payout):
        assert await count(db, table) == 0


async def test_refuses(db, monkeypatch):
    with monkeypatch.context() as live:
        live.setattr(settings, "ENVIRONMENT", "production")
        with pytest.raises(SystemExit, match="production"):
            await practice_shop.main()
    monkeypatch.setattr(settings, "ENCRYPTION_KEY", "")
    with pytest.raises(SystemExit, match="ENCRYPTION_KEY"):
        await practice_shop.main()
    assert await count(db, User) == 0


async def test_the_owner_signs_in_with_a_new_password(db, outbox):
    await practice_shop.main()
    r = await client().post(
        f"{AUTH}/login", json={"email": practice_shop.EMAIL, "password": PASSWORD}
    )
    assert r.status_code == 401  # nobody knows the first one
    await client().post(f"{AUTH}/forgot-password", json={"email": practice_shop.EMAIL})
    r = await client().post(
        f"{AUTH}/reset-password",
        json={"token": outbox[-1].token, "new_password": PASSWORD},
    )
    assert r.status_code == 200, r.text
    owner = await log_in(outbox, practice_shop.EMAIL)
    [mine] = (await owner.get(f"{AUTH}/me")).json()["merchants"]
    home = (
        await owner.get(
            f"/api/v1/merchants/{mine['merchant_id']}/home?period=last_30_days"
        )
    ).json()
    assert home["payments"] and all(p["simulated"] for p in home["payments"])


async def test_it_is_in_the_log(efua, db):
    await practice_shop.main()
    [line] = await db.exec(
        select(Activity).where(Activity.event == "practice_shop_filled")
    )
    assert line.user_id is None and line.merchant_id


async def test_only_paid_payments_are_covered(db):
    """Also with the holds: what is owed is what no payout covered"""
    await practice_shop.main()
    [shop] = (await db.exec(select(Merchant.id))).all()
    left = await db.exec(
        select(payments.not_for_payout(shop, utc_now() + timedelta(days=30)))
    )
    assert left.one() == 0
    assert await count(db, Payment, col(Payment.payout_id).is_(None)) == await count(
        db, Payment, Payment.status == PaymentStatus.FAILED
    )
