"""Checking the papers of registered businesses"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Response
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.app.auth.deps import CurrentSession, DbSession
from backend.app.auth.models import StaffRole, User
from backend.app.auth.schema import Message
from backend.app.merchants import papers
from backend.app.merchants.models import FileKind, Merchant, Papers
from backend.app.merchants.service import find_merchants, lock_merchant
from backend.app.merchants.terms import Limits
from backend.app.staff.activity import record, without_private_parts
from backend.app.staff.deps import require_staff
from backend.app.staff.models import Event
from backend.app.staff.schema import (
    BusinessToCheck,
    Code,
    PapersDetails,
    Reason,
    ShopName,
    ShopPapers,
)
from backend.app.staff.service import lock_people, use_code

router = APIRouter(prefix="/staff/papers", tags=["staff"])

CHECKERS = (StaffRole.COMPLIANCE, StaffRole.ADMIN)
can_check = Depends(require_staff(*CHECKERS))

FILE_NAMES = {
    FileKind.JPG: "certificate.jpg",
    FileKind.PNG: "certificate.png",
    FileKind.PDF: "certificate.pdf",
}


@router.get("/{papers_id}/file")
async def open_file(
    papers_id: uuid.UUID, user: Annotated[User, can_check], session: DbSession
) -> Response:
    found = await papers.find(papers_id, session)
    record(user.id, Event.PAPERS_OPENED, session, merchant_id=found.merchant_id)
    await session.commit()
    return Response(
        await papers.read_file(found, session),
        media_type=found.file_kind.value,
        headers={
            "Cache-Control": "private, no-store",
            # A stranger made this file, so nothing in it may run or load
            "Content-Security-Policy": "default-src 'none'; sandbox",
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": f'inline; filename="{FILE_NAMES[found.file_kind]}"',
        },
    )


async def _open(
    signed_in: tuple[User, uuid.UUID], papers_id: uuid.UUID, session: AsyncSession
) -> tuple[Papers, Merchant]:
    """Locks the shop first, then the person, like everywhere else"""
    user, session_id = signed_in
    found = await papers.find(papers_id, session)
    shop = await lock_merchant(found.merchant_id, session)
    await lock_people(user, session_id, set(), set(CHECKERS), session)
    await session.refresh(found)
    papers.check_waits(found)
    return found, shop


@router.post("/{papers_id}/approve", dependencies=[can_check])
async def approve_business(
    papers_id: uuid.UUID, data: Code, signed_in: CurrentSession, session: DbSession
) -> Message:
    """One person is enough, because the papers are the reason"""
    user, _ = signed_in
    found, shop = await _open(signed_in, papers_id, session)
    # Before any change, because a wrong code is saved in the log
    await use_code(user, data.code, session)
    changes = papers.limits_when_approved(shop).in_log(Limits.of(shop))
    record(
        user.id,
        Event.BUSINESS_APPROVED,
        session,
        merchant_id=shop.id,
        detail=changes or None,
    )
    await papers.approve(shop, found, session)
    return Message(message="Approved")


@router.post("/{papers_id}/refuse", dependencies=[can_check])
async def refuse_business(
    papers_id: uuid.UUID, data: Reason, signed_in: CurrentSession, session: DbSession
) -> Message:
    user, _ = signed_in
    found, shop = await _open(signed_in, papers_id, session)
    record(
        user.id,
        Event.BUSINESS_REFUSED,
        session,
        merchant_id=shop.id,
        detail=without_private_parts(data.reason),
    )
    await papers.refuse(shop, found, data.reason, session)
    return Message(message="Refused")


async def list_to_check(user: User, session: AsyncSession) -> list[BusinessToCheck]:
    if user.staff_role not in CHECKERS:
        return []
    waiting = await papers.list_waiting(session)
    shops = {
        shop.id: shop
        for shop in await find_merchants({p.merchant_id for p in waiting}, session)
    }
    return [
        BusinessToCheck(
            id=p.id,
            shop=ShopName.model_validate(shops[p.merchant_id], from_attributes=True),
            sent_at=p.created_at,
        )
        for p in waiting
    ]


async def of_shop(
    merchant_id: uuid.UUID, user: User, session: AsyncSession
) -> ShopPapers | None:
    found = await papers.latest(merchant_id, session)
    return found and ShopPapers(
        **papers.progress(found),
        details=await _details(found, session) if user.staff_role in CHECKERS else None,
    )


async def _details(found: Papers, session: AsyncSession) -> PapersDetails:
    number, tin = (
        papers.read(found, encrypted)
        for encrypted in (found.registration_number, found.tin)
    )
    return PapersDetails(
        id=found.id,
        registration_number=number and number.decode(),
        tin=tin and tin.decode(),
        file_kind=found.file_kind if await papers.has_file(found, session) else None,
    )
