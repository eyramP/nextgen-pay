"""Checking the papers of registered businesses"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Response
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.app.auth.deps import DbSession
from backend.app.auth.models import StaffRole, User
from backend.app.merchants import papers
from backend.app.merchants.models import FileKind, Papers
from backend.app.merchants.service import find_merchants
from backend.app.staff.activity import record
from backend.app.staff.deps import require_staff
from backend.app.staff.models import Event
from backend.app.staff.schema import (
    BusinessToCheck,
    PapersDetails,
    ShopName,
    ShopPapers,
)

router = APIRouter(prefix="/staff/papers", tags=["staff"])

CHECKERS = (StaffRole.COMPLIANCE, StaffRole.ADMIN)
CanCheck = Annotated[User, Depends(require_staff(*CHECKERS))]

FILE_NAMES = {
    FileKind.JPG: "certificate.jpg",
    FileKind.PNG: "certificate.png",
    FileKind.PDF: "certificate.pdf",
}


@router.get("/{papers_id}/file")
async def open_file(
    papers_id: uuid.UUID, user: CanCheck, session: DbSession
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
        status=found.status,
        sent_at=found.created_at,
        details=_details(found) if user.staff_role in CHECKERS else None,
    )


def _details(found: Papers) -> PapersDetails:
    number, tin = (
        papers.read(found, encrypted)
        for encrypted in (found.registration_number, found.tin)
    )
    return PapersDetails(
        id=found.id,
        registration_number=number and number.decode(),
        tin=tin and tin.decode(),
        file_kind=found.file_kind,
    )
