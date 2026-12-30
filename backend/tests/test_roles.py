import uuid

import pytest
from fastapi import Depends
from sqlalchemy import text
from sqlmodel import select

from backend.app.auth.models import StaffRole, User
from backend.app.main import app
from backend.app.merchants.deps import require_permission
from backend.app.merchants.models import MerchantMember, MerchantRole
from backend.app.merchants.permissions import Permission
from backend.app.merchants.service import new_merchant
from backend.app.scripts.add_staff import add_staff
from backend.app.staff.deps import require_staff
from backend.tests.conftest import AUTH, activated, client, log_in


# Real routes arrive with payments. These only exercise the guards
@app.get("/test/merchants/{merchant_id}/refund")
async def refund(member=Depends(require_permission(Permission.REFUND))):
    return {"merchant": str(member.merchant_id)}


@app.get("/test/merchants/{merchant_id}/request")
async def request_payment(
    member=Depends(require_permission(Permission.REQUEST_PAYMENT)),
):
    return {}


@app.get("/test/staff/finance")
async def finance(user=Depends(require_staff(StaffRole.FINANCE))):
    return {}


async def set_role(db, role: MerchantRole):
    member = (await db.exec(select(MerchantMember))).one()
    member.role = role
    await db.commit()
    return member.merchant_id


@pytest.mark.parametrize(
    "role,can_refund,can_request",
    [
        (MerchantRole.OWNER, 200, 200),
        (MerchantRole.ADMIN, 200, 200),
        (MerchantRole.DEVELOPER, 403, 403),
        (MerchantRole.CASHIER, 403, 200),
    ],
)
async def test_what_each_role_can_do(ama, db, role, can_refund, can_request):
    id = await set_role(db, role)
    assert (await ama.get(f"/test/merchants/{id}/refund")).status_code == can_refund
    assert (await ama.get(f"/test/merchants/{id}/request")).status_code == can_request


async def test_another_merchant_looks_like_it_does_not_exist(ama, db):
    other = new_merchant("Kofi's Shop")
    db.add(other)
    await db.commit()
    theirs = await ama.get(f"/test/merchants/{other.id}/refund")
    missing = await ama.get(f"/test/merchants/{uuid.uuid4()}/refund")
    assert theirs.status_code == missing.status_code == 404
    assert theirs.text == missing.text


async def test_signed_out_people_reach_nothing():
    url = f"/test/merchants/{uuid.uuid4()}/refund"
    assert (await client().get(url)).status_code == 401
    assert (await client().get("/test/staff/finance")).status_code == 401


async def test_staff_guard_lets_in_only_named_roles(ama, outbox, db):
    assert (await ama.get("/test/staff/finance")).status_code == 404

    await add_staff("Efua@example.com", StaffRole.ADMIN, "Efua", "Owusu")
    r = await client().post(
        f"{AUTH}/reset-password",
        json={"token": outbox[-1].token, "new_password": "correct-horse-1"},
    )
    assert r.status_code == 200
    efua = await log_in(outbox, "efua@example.com", ip="10.0.0.5")
    # Being an admin is not enough on its own
    assert (await efua.get("/test/staff/finance")).status_code == 403
    await add_staff("efua@example.com", StaffRole.FINANCE, "Efua", "Owusu")
    assert (await efua.get("/test/staff/finance")).status_code == 200


async def test_merchant_team_members_cannot_become_staff(outbox, db):
    await activated(outbox, "ama@example.com")
    with pytest.raises(SystemExit):
        await add_staff("ama@example.com", StaffRole.ADMIN, "Ama", "Mensah")
    assert (await db.exec(select(User.staff_role))).one() is None


async def test_deleting_a_merchant_removes_its_team(ama, db):
    await db.exec(text("delete from merchant"))
    await db.commit()
    assert (await ama.get(f"{AUTH}/me")).json()["merchants"] == []
