"""Compliance or an admin decides about the papers of a business, and the owner hears it"""

import asyncio
import uuid
from datetime import timedelta

import pytest
from sqlmodel import col, func, select, update

from backend.app.auth.models import StaffRole, utc_now
from backend.app.core.celery_app import celery_app
from backend.app.core.config import settings
from backend.app.core.emails import messages
from backend.app.merchants.models import (
    Merchant,
    MerchantKind,
    MerchantMember,
    MerchantRole,
    Papers,
    PapersFile,
)
from backend.app.merchants.old_files import forget_refused_files
from backend.app.staff.models import Activity
from backend.tests.conftest import client
from backend.tests.test_changing_terms import limits, news
from backend.tests.test_holds import SUNDAY, held, sell
from backend.tests.test_papers import JPG, file_of, papers, send
from backend.tests.test_pausing import approve as approve_change
from backend.tests.test_pausing import home, pause, someone, to_do
from backend.tests.test_payments import pay
from backend.tests.test_payout_account import add
from backend.tests.test_payouts import (
    SEVEN,
    after,
    at,
    pay_if_due,
    payouts,
    share,
    totals,
)

WHY = "The photo is too dark to read"
STANDARD = (10_000_00, 100_000_00)
FIRST = (1_000_00, 5_000_00)


@pytest.fixture
async def kojo(outbox):
    return await someone(outbox, "kojo", StaffRole.COMPLIANCE, "10.0.0.8")


@pytest.fixture
async def efua(outbox):
    return await someone(outbox, "efua", StaffRole.ADMIN, "10.0.0.9")


@pytest.fixture
async def sent(ama, shop, outbox) -> str:
    assert (await send(ama, shop)).status_code == 201
    return shop


async def id_of_papers(db) -> str:
    query = select(Papers.id).order_by(col(Papers.created_at).desc()).limit(1)
    return str((await db.exec(query)).one())


async def approve(who, id: str, code: str | None = None):
    return await who[0].post(
        f"/api/v1/staff/papers/{id}/approve", json={"code": code or who[1].code(30)}
    )


async def refuse(who, id: str, reason=WHY):
    return await who[0].post(
        f"/api/v1/staff/papers/{id}/refuse", json={"reason": reason}
    )


async def now(db) -> tuple[MerchantKind, tuple[int, int]]:
    query = select(Merchant).execution_options(populate_existing=True)
    shop = (await db.exec(query)).one()
    return shop.kind, (shop.payment_limit, shop.daily_limit)


async def log(db) -> list[tuple[str, str]]:
    lines = await db.exec(
        select(Activity.event, Activity.detail)
        .where(col(Activity.event).like("business_%"))
        .order_by(col(Activity.id))
    )
    return [tuple(line) for line in lines]


# Approving


async def test_an_approved_shop_is_a_business_that_can_take_more(
    ama, sent, kojo, db, outbox
):
    assert (await pay(ama, sent, 5_000_00)).status_code == 422
    outbox.clear()
    r = await approve(kojo, await id_of_papers(db))
    assert r.status_code == 200, r.text
    assert await now(db) == (MerchantKind.BUSINESS, STANDARD)
    assert (await pay(ama, sent, 5_000_00)).status_code == 201

    [email] = outbox
    assert email.to == "ama@example.com" and "approved" in email.subject
    assert "GHS 10,000.00" in email.body and "GHS 100,000.00" in email.body
    assert (await news(ama))[0]["title"] == "Your business is approved"
    business = (await home(ama, sent))["business"]
    assert business["kind"] == "business"
    assert business["papers"]["status"] == "approved"
    assert business["papers"]["reason"] is None
    assert (await papers(kojo, sent))["status"] == "approved"
    assert (await to_do(kojo))["businesses"] == []
    # One set is enough
    assert (await send(ama, sent, key="papers-key-2")).status_code == 409


async def test_an_admin_may_too_and_other_roles_may_not(ama, sent, efua, outbox, db):
    id = await id_of_papers(db)
    for role in (StaffRole.SUPPORT, StaffRole.FINANCE):
        other = await someone(outbox, role.value, role, "10.0.0.7")
        assert (await approve(other, id)).status_code == 403
        assert (await refuse(other, id)).status_code == 403
    assert (await ama.post(f"/api/v1/staff/papers/{id}/approve")).status_code == 404
    assert (await client().post(f"/api/v1/staff/papers/{id}/refuse")).status_code == 401
    assert (await now(db))[1] == FIRST
    assert (await approve(efua, id)).status_code == 200


@pytest.mark.parametrize(
    "before, afterwards",
    [
        ((20_000_00, 50_000_00), (20_000_00, 100_000_00)),
        ((500_00, 200_000_00), (10_000_00, 200_000_00)),
        ((300_000_00, 300_000_00), (300_000_00, 300_000_00)),
        ((500_00, 500_00), STANDARD),
    ],
)
async def test_higher_limits_stay(sent, kojo, db, outbox, before, afterwards):
    await db.exec(
        update(Merchant).values(payment_limit=before[0], daily_limit=before[1])
    )
    await db.commit()
    assert (await approve(kojo, await id_of_papers(db))).status_code == 200
    assert (await now(db))[1] == afterwards


async def test_a_request_for_other_limits_ends(sent, kojo, efua, db):
    """It was asked for what the shop was before"""
    asked = (await limits(kojo, sent, 2_000_00, 5_000_00)).json()["limits_request"]
    await approve(kojo, await id_of_papers(db))
    assert (await approve_change(efua, asked["id"])).status_code == 409
    assert (await now(db))[1] == STANDARD


async def test_a_wrong_or_used_code_changes_nothing(sent, kojo, db):
    id = await id_of_papers(db)
    assert (await approve(kojo, id, "000000")).status_code == 400
    assert (await approve(kojo, id, kojo[1].code())).status_code == 400  # used
    assert await now(db) == (MerchantKind.INDIVIDUAL, FIRST)
    assert await log(db) == []


async def test_it_does_not_let_a_paused_shop_continue(ama, sent, kojo, db):
    await pause(kojo, sent, "all")
    await approve(kojo, await id_of_papers(db))
    assert (await home(ama, sent))["pause"]["level"] == "all"


# The hold


async def test_new_payments_are_no_longer_held(
    ama, shop, kojo, db, outbox, monkeypatch
):
    monkeypatch.setattr(settings, "HOLD_PERCENT", 10)
    await add(ama, shop, outbox)
    first = await sell(ama, shop, db)
    await send(ama, shop)
    waiting = await sell(ama, shop, db)
    # Already on its way when it is approved
    await approve(kojo, await id_of_papers(db))
    new = await sell(ama, shop, db)
    assert (first.held, waiting.held, new.held) == (held(100_00), held(100_00), 0)
    assert new.held_until is None

    # What was held is released on its own day
    await db.refresh(first)
    assert first.held_until == at(after(SUNDAY, 7), 18)
    await pay_if_due(SEVEN)
    [payout] = await payouts(ama, shop)
    assert payout["amount"] == 3 * share(100_00) - 2 * held(100_00)
    await pay_if_due(SEVEN + timedelta(days=7))
    released = (await payouts(ama, shop))[0]
    assert released["released"] == released["amount"] == 2 * held(100_00)
    await totals(db)


async def test_saying_it_is_a_business_or_a_refusal_ends_no_hold(
    ama, sent, kojo, db, monkeypatch
):
    monkeypatch.setattr(settings, "HOLD_PERCENT", 10)
    await db.exec(update(Merchant).values(kind=MerchantKind.BUSINESS))
    await db.commit()
    assert (await sell(ama, sent, db)).held == held(100_00)
    await refuse(kojo, await id_of_papers(db))
    assert (await sell(ama, sent, db)).held == held(100_00)


# Refusing


async def test_a_refused_owner_reads_why_and_sends_again(ama, sent, kojo, db, outbox):
    outbox.clear()
    r = await refuse(kojo, await id_of_papers(db))
    assert r.status_code == 200, r.text
    assert await now(db) == (MerchantKind.INDIVIDUAL, FIRST)
    [email] = outbox
    assert email.to == "ama@example.com" and WHY in email.body
    assert (await home(ama, sent))["business"]["papers"]["status"] == "refused"
    assert (await ama.get(f"{sent}/papers")).json()["papers"]["reason"] == WHY
    # Never on a locked screen
    [item] = await news(ama)
    assert item["title"] == "We couldn't approve your business"
    assert item["problem"] and item["path"] == "/dashboard/papers"
    assert WHY not in str(item)

    assert (await send(ama, sent, key="papers-key-2")).status_code == 201
    assert (await to_do(kojo))["businesses"] != []
    assert (await home(ama, sent))["business"]["papers"]["reason"] is None
    assert (await approve(kojo, await id_of_papers(db))).status_code == 200
    assert (await now(db))[0] == MerchantKind.BUSINESS


@pytest.mark.parametrize("reason", ["", "  ", "x" * 501, "a\x00b c"])
async def test_a_refusal_needs_a_reason(sent, kojo, db, reason):
    assert (await refuse(kojo, await id_of_papers(db), reason)).status_code == 422
    assert (await to_do(kojo))["businesses"] != []


async def test_only_the_owner_hears_it(ama, sent, kojo, db):
    await refuse(kojo, await id_of_papers(db))
    kinds = (await ama.get(f"{sent}/notifications")).json()["kinds"]
    assert [k["always_on"] for k in kinds if k["kind"] == "business_checked"] == [True]
    for role in (MerchantRole.ADMIN, MerchantRole.DEVELOPER, MerchantRole.CASHIER):
        await db.exec(update(MerchantMember).values(role=role))
        await db.commit()
        assert (await home(ama, sent))["business"] is None
        assert WHY not in str(await home(ama, sent)) and await news(ama) == []


# Either way


async def test_two_decisions_at_once_have_one_result(sent, kojo, efua, db, outbox):
    outbox.clear()
    id = await id_of_papers(db)
    done = await asyncio.gather(approve(kojo, id), refuse(efua, id), approve(efua, id))
    assert sorted(r.status_code for r in done) == [200, 409, 409]
    assert len(await log(db)) == len(outbox) == 1
    found = (await papers(kojo, sent))["status"]
    is_business = (await now(db))[1] == STANDARD
    assert found == ("approved" if is_business else "refused")


async def test_a_decision_is_final(sent, kojo, efua, db):
    id = await id_of_papers(db)
    await refuse(kojo, id)
    for again in (await approve(efua, id), await refuse(efua, id)):
        assert again.status_code == 409 and "already" in again.text
    assert (await approve(efua, str(uuid.uuid4()))).status_code == 404


async def test_both_are_in_the_log_without_private_parts(ama, sent, kojo, efua, db):
    await refuse(kojo, await id_of_papers(db), "Call 024 412 3456, ama@example.com")
    await send(ama, sent, key="papers-key-2")
    await approve(efua, await id_of_papers(db))
    (refused, why), (approved, what) = await log(db)
    assert (refused, approved) == ("business_refused", "business_approved")
    assert "3456" in why and "412" not in why and "ama@" not in why
    assert "GHS 1,000.00 to GHS 10,000.00" in what


async def test_an_email_that_fails_changes_nothing(sent, kojo, db, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError

    monkeypatch.setattr(messages, "send_business_approved_email", broken)
    assert (await approve(kojo, await id_of_papers(db))).status_code == 200
    assert (await now(db))[1] == STANDARD


async def test_someone_signed_out_meanwhile_decides_nothing(sent, kojo, db):
    id = await id_of_papers(db)
    await kojo[0].post("/api/v1/auth/logout")
    assert (await refuse(kojo, id)).status_code == 401


# Files of refused papers


async def test_refused_files_are_deleted_after_90_days(ama, sent, kojo, db):
    refused = await id_of_papers(db)
    await refuse(kojo, refused)
    await send(ama, sent, key="papers-key-2")
    await approve(kojo, await id_of_papers(db), kojo[1].code(30))

    async def decided(days: int) -> int:
        """How many files are left"""
        await db.exec(
            update(Papers).values(decided_at=utc_now() - timedelta(days=days))
        )
        await db.commit()
        await forget_refused_files()
        return (await db.exec(select(func.count()).select_from(PapersFile))).one()

    assert await decided(89) == 2
    assert await decided(91) == 1  # the approved one stays
    row = await db.get(Papers, uuid.UUID(refused), populate_existing=True)
    assert (row.status.value, row.reason) == ("refused", WHY)
    r = await kojo[0].get(file_of({"id": refused}))
    assert r.status_code == 404 and JPG not in r.content


async def test_the_page_says_a_file_is_gone(sent, kojo, db):
    await refuse(kojo, await id_of_papers(db))
    assert (await papers(kojo, sent))["details"]["file_kind"] == "image/jpeg"
    await db.exec(update(Papers).values(decided_at=utc_now() - timedelta(days=91)))
    await db.commit()
    await forget_refused_files()
    details = (await papers(kojo, sent))["details"]
    assert details["file_kind"] is None and details["tin"]


async def test_waiting_files_stay_however_old(sent, db):
    await db.exec(update(Papers).values(created_at=utc_now() - timedelta(days=400)))
    await db.commit()
    await forget_refused_files()
    assert (await db.exec(select(func.count()).select_from(PapersFile))).one() == 1


def test_it_happens_by_itself():
    celery_app.loader.import_default_modules()
    job = celery_app.conf.beat_schedule["forget-refused-files"]
    assert job["task"] in celery_app.tasks
