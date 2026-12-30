"""A business sends its papers, and only compliance and admins see them"""

import asyncio
import base64
import uuid

import pytest
from sqlalchemy import text
from sqlmodel import col, select, update
from starlette.requests import ClientDisconnect

from backend.app.auth.models import StaffRole, User
from backend.app.core.config import settings
from backend.app.core.db import engine
from backend.app.core.logging import logger
from backend.app.merchants.models import (
    Merchant,
    MerchantKind,
    MerchantMember,
    MerchantRole,
)
from backend.app.staff.models import Activity
from backend.tests.conftest import activated, client, log_in
from backend.tests.test_pausing import (
    home,
    log,
    someone,
    staff_shop,
    to_do,
)

NUMBER = "CS123456789"
TIN = "C0001234567"
JPG = b"\xff\xd8\xff\xe0 a photo of the certificate"
PNG = b"\x89PNG\r\n\x1a\n a scan of the certificate"
PDF = b"%PDF-1.7 the certificate"
MB = 1024 * 1024


async def send(who, shop, file=JPG, key="papers-key-1", **changes):
    data = {
        "registration_number": NUMBER,
        "tin": TIN,
        "certificate": base64.b64encode(file).decode(),
    }
    return await who.post(
        f"{shop}/papers", json=data | changes, headers={"Idempotency-Key": key}
    )


async def papers(who, shop) -> dict | None:
    """What our staff see on the shop's page"""
    r = await who[0].get(staff_shop(shop))
    assert r.status_code == 200, r.text
    return r.json()["papers"]


def file_of(details: dict) -> str:
    return f"/api/v1/staff/papers/{details['id']}/file"


async def open_file(who, shop):
    return await who[0].get(file_of((await papers(who, shop))["details"]))


async def make_business(shop: str, db) -> None:
    await db.exec(
        update(Merchant)
        .where(col(Merchant.id) == uuid.UUID(shop.split("/")[-1]))
        .values(kind=MerchantKind.BUSINESS)
    )
    await db.commit()


@pytest.fixture
async def kojo(outbox):
    """He works in compliance"""
    return await someone(outbox, "kojo", StaffRole.COMPLIANCE, "10.0.0.8")


@pytest.fixture
async def efua(outbox):
    return await someone(outbox, "efua", StaffRole.ADMIN, "10.0.0.9")


@pytest.fixture
async def sent(ama, shop) -> str:
    r = await send(ama, shop)
    assert r.status_code == 201, r.text
    return shop


# The owner sends them


async def test_the_owner_sends_papers_and_sees_they_are_being_checked(ama, shop):
    assert (await ama.get(f"{shop}/papers")).json() == {
        "kind": "individual",
        "papers": None,
    }
    r = await send(ama, shop)
    assert r.status_code == 201
    assert r.json()["papers"]["status"] == "waiting"
    assert (await ama.get(f"{shop}/papers")).json() == r.json()
    assert (await home(ama, shop))["business"] == r.json()
    # Not even to the owner: whoever takes over their account would have them all
    assert NUMBER not in r.text and TIN not in r.text


async def test_home_says_when_a_business_has_sent_nothing(ama, shop, db):
    await make_business(shop, db)
    assert (await home(ama, shop))["business"] == {"kind": "business", "papers": None}


async def test_one_set_at_a_time(ama, sent):
    r = await send(ama, sent, key="papers-key-2")
    assert r.status_code == 409 and "already" in r.text


async def test_sending_again_after_a_lost_reply_counts_once(ama, sent, kojo):
    again = await send(ama, sent)
    assert again.status_code == 201
    assert again.json() == (await ama.get(f"{sent}/papers")).json()
    assert len((await to_do(kojo))["businesses"]) == 1


async def test_two_at_once_make_one_set(ama, shop, kojo):
    same = await asyncio.gather(*(send(ama, shop) for _ in range(4)))
    assert [r.status_code for r in same] == [201] * 4
    assert len((await to_do(kojo))["businesses"]) == 1


async def test_two_different_ones_at_once_make_one_set(ama, shop):
    sent = await asyncio.gather(
        *(send(ama, shop, key=f"papers-key-{n}") for n in range(4))
    )
    assert sorted(r.status_code for r in sent) == [201, 409, 409, 409]


async def test_only_the_owner_sends_them_or_sees_how_it_goes(ama, sent, outbox, db):
    await activated(outbox, "kofi@example.com")
    kofi = await log_in(outbox, "kofi@example.com")
    assert (await send(kofi, sent)).status_code == 404
    assert (await kofi.get(f"{sent}/papers")).status_code == 404
    assert (await client().get(f"{sent}/papers")).status_code == 401
    assert (await send(client(), sent)).status_code == 401

    person = (
        await db.exec(select(User.id).where(User.email == "kofi@example.com"))
    ).one()
    member = MerchantMember(
        user_id=person,
        merchant_id=uuid.UUID(sent.split("/")[-1]),
        role=MerchantRole.ADMIN,
    )
    db.add(member)
    for role in (MerchantRole.ADMIN, MerchantRole.DEVELOPER, MerchantRole.CASHIER):
        member.role = role
        await db.commit()
        assert (await send(kofi, sent)).status_code == 403
        assert (await kofi.get(f"{sent}/papers")).status_code == 403
        assert (await home(kofi, sent))["business"] is None


# What is accepted


@pytest.mark.parametrize(
    "file, kind",
    [(JPG, "image/jpeg"), (PNG, "image/png"), (PDF, "application/pdf")],
)
async def test_the_file_comes_back_as_it_was(ama, shop, kojo, file, kind):
    assert (await send(ama, shop, file)).status_code == 201
    r = await open_file(kojo, shop)
    assert r.status_code == 200 and r.content == file
    assert r.headers["content-type"] == kind


@pytest.mark.parametrize(
    "file",
    [
        b"",
        b"<script>alert(1)</script>",
        b"<svg xmlns='http://www.w3.org/2000/svg' onload='alert(1)'/>",
        b"GIF89a",
        b"PK\x03\x04 a Word document",
        b"<html>%PDF-1.7</html>",
    ],
)
async def test_other_kinds_are_refused_whatever_their_name(ama, shop, file):
    r = await send(ama, shop, file, name="certificate.pdf", type="application/pdf")
    assert r.status_code == 422 and "JPG, PNG or PDF" in r.text
    assert (await ama.get(f"{shop}/papers")).json()["papers"] is None


async def test_up_to_5_mb(ama, shop, kojo):
    largest = PDF + b"0" * (5 * MB - len(PDF))
    for size in (largest + b"0", largest * 2):
        r = await send(ama, shop, size)
        assert r.status_code == 413 and "5 MB" in r.text
    assert (await send(ama, shop, largest)).status_code == 201
    assert (await open_file(kojo, shop)).content == largest


@pytest.mark.parametrize(
    "field, typed, kept",
    [
        ("registration_number", " cs123456789 ", NUMBER),
        ("registration_number", "BN-12/345 678", "BN-12/345 678"),
        ("tin", "c000 123 4567", TIN),
        ("tin", "gha-123456789-0", "GHA-123456789-0"),
        ("tin", "GHA1234567890", "GHA-123456789-0"),
    ],
)
async def test_numbers_are_kept_the_same_way(ama, shop, kojo, field, typed, kept):
    assert (await send(ama, shop, **{field: typed})).status_code == 201
    assert (await papers(kojo, shop))["details"][field] == kept


@pytest.mark.parametrize(
    "field, typed, says",
    [
        ("registration_number", "", "registration number"),
        ("registration_number", "ABCDEF", "registration number"),
        ("registration_number", "CS 1", "registration number"),
        ("registration_number", "1" * 31, "registration number"),
        ("registration_number", "CS12345\x00", "registration number"),
        ("tin", "0009876543", "TIN"),
        ("tin", "C٠٠٠١٢٣٤٥٦٧", "TIN"),
        ("tin", 123, "Something is missing"),
        ("certificate", None, "Something is missing"),
        ("certificate", "not base64!", "Something is missing"),
    ],
)
async def test_wrong_numbers_are_explained(ama, shop, field, typed, says):
    r = await send(ama, shop, **{field: typed})
    assert r.status_code == 422 and says in r.json()["detail"]["message"]
    if len(str(typed)) > 5:
        assert str(typed) not in r.text


# Our staff


async def test_compliance_and_admins_have_it_to_do(ama, sent, kojo, efua, outbox):
    for who in (kojo, efua):
        (business,) = (await to_do(who))["businesses"]
        assert business["shop"]["business_name"] == "Ama's Shop"
        # The numbers are on the shop's page, where a visit is in the log
        assert set(business) == {"id", "shop", "sent_at"}
    for role in (StaffRole.SUPPORT, StaffRole.FINANCE):
        other = await someone(outbox, role.value, role, "10.0.0.7")
        assert (await to_do(other))["businesses"] == []


async def test_other_roles_see_only_that_it_is_being_checked(ama, sent, kojo, outbox):
    details = (await papers(kojo, sent))["details"]
    assert details["registration_number"] == NUMBER and details["tin"] == TIN
    for role in (StaffRole.SUPPORT, StaffRole.FINANCE):
        other = await someone(outbox, role.value, role, "10.0.0.7")
        seen = await papers(other, sent)
        assert seen["status"] == "waiting" and seen["details"] is None
        r = await other[0].get(file_of(details))
        assert r.status_code == 403 and r.headers["content-type"] == "application/json"
    assert (await ama.get(file_of(details))).status_code == 404
    assert (await client().get(file_of(details))).status_code == 401


async def test_nobody_sent_anything(kojo, shop):
    assert await papers(kojo, shop) is None
    assert (await to_do(kojo))["businesses"] == []
    r = await kojo[0].get(file_of({"id": uuid.uuid4()}))
    assert r.status_code == 404


async def test_opening_the_file_is_in_the_log_first(sent, kojo, db, monkeypatch):
    details = (await papers(kojo, sent))["details"]
    assert await log(db) == []
    assert (await kojo[0].get(file_of(details))).status_code == 200
    assert await log(db) == ["papers_opened"]

    # When its line can't be saved, nothing is shown
    async def fails(self):
        raise RuntimeError("no log")

    monkeypatch.setattr("sqlmodel.ext.asyncio.session.AsyncSession.commit", fails)
    r = await kojo[0].get(file_of(details))
    assert r.status_code == 500 and JPG not in r.content


async def test_the_browser_keeps_and_runs_nothing(sent, kojo):
    r = await open_file(kojo, sent)
    assert "no-store" in r.headers["cache-control"]
    assert r.headers["x-content-type-options"] == "nosniff"
    assert "default-src 'none'" in r.headers["content-security-policy"]
    assert r.headers["content-disposition"] == 'inline; filename="certificate.jpg"'


# Kept secret


async def test_a_copy_of_the_database_shows_nothing(sent, db):
    for table in ("papers", "papersfile"):
        (row,) = (await db.exec(text(f"select t::text from {table} t"))).all()
        assert NUMBER not in row[0] and TIN not in row[0]
        for part in (JPG, JPG.hex().encode(), base64.b64encode(JPG)):
            assert part.decode("latin-1") not in row[0]


async def test_nothing_private_is_in_the_logs(ama, shop, kojo, db):
    lines: list[str] = []
    sink = logger.add(lines.append, level="DEBUG")
    try:
        await send(ama, shop, b"<html>", key="papers-key-0")
        await send(ama, shop, tin="C-wrong-99")
        await send(ama, shop)
        await open_file(kojo, shop)
    finally:
        logger.remove(sink)
    kept = "".join(lines) + "".join(
        line.detail or "" for line in await db.exec(select(Activity))
    )
    for private in (NUMBER, TIN, "C-wrong-99", "a photo of"):
        assert private not in kept


async def test_an_unexpected_error_does_not_log_them(ama, shop, monkeypatch):
    """On a developer's computer the log shows the values around an error"""

    async def fails(self):
        raise RuntimeError("no database")

    lines: list[str] = []
    sink = logger.add(lines.append, level="DEBUG", diagnose=True, backtrace=True)
    monkeypatch.setattr("sqlmodel.ext.asyncio.session.AsyncSession.flush", fails)
    try:
        assert (await send(ama, shop)).status_code == 500
    finally:
        logger.remove(sink)
    kept = "".join(lines)
    assert "no database" in kept
    for private in (NUMBER, TIN, "a photo of"):
        assert private not in kept


async def slowly(ama, shop, parts):
    return await ama.post(
        f"{shop}/papers", content=parts, headers={"Idempotency-Key": "papers-key-1"}
    )


async def test_a_slow_connection_keeps_no_one_waiting(ama, shop):
    """The database has few connections, and a photo can take minutes"""
    in_use = []

    async def parts():
        yield b"{"
        in_use.append(engine.pool.checkedout())
        yield b"}"

    before = engine.pool.checkedout()
    assert (await slowly(ama, shop, parts())).status_code == 422
    assert in_use == [before]


async def test_a_lost_connection_is_not_an_error_of_ours(ama, shop):
    async def parts():
        yield f'{{"tin": "{TIN}"'.encode()
        raise ClientDisconnect

    lines: list[str] = []
    sink = logger.add(lines.append, level="ERROR", diagnose=True)
    try:
        assert (await slowly(ama, shop, parts())).status_code == 400
    finally:
        logger.remove(sink)
    assert lines == []


async def test_without_the_key_nothing_is_taken(ama, shop, monkeypatch):
    monkeypatch.setattr(settings, "ENCRYPTION_KEY", "")
    r = await send(ama, shop)
    assert r.status_code == 503 and "ENCRYPTION_KEY" not in r.text
    assert (await ama.get(f"{shop}/papers")).json()["papers"] is None


async def test_with_another_key_the_page_opens_without_them(sent, kojo, monkeypatch):
    monkeypatch.setattr(settings, "ENCRYPTION_KEY", "another-key-" + "0" * 30)
    details = (await papers(kojo, sent))["details"]
    assert details["registration_number"] is None and details["tin"] is None
    r = await kojo[0].get(file_of(details))
    assert r.status_code == 503 and "ENCRYPTION_KEY" in r.text
