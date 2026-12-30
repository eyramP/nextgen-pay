"""The papers that show a business is registered. Its numbers and certificate are only
ever stored encrypted, and only read again for those who check them."""

import asyncio
import re
import uuid
from collections.abc import Sequence

from cryptography.fernet import InvalidToken
from fastapi import HTTPException
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.app.auth.models import utc_now
from backend.app.core.config import settings
from backend.app.core.emails import messages
from backend.app.core.encryption import decrypt, encrypt
from backend.app.core.errors import api_error
from backend.app.core.logging import get_logger
from backend.app.merchants.deps import allows
from backend.app.merchants.models import (
    FileKind,
    Merchant,
    MerchantKind,
    MerchantMember,
    Papers,
    PapersFile,
    PapersStatus,
)
from backend.app.merchants.permissions import Permission
from backend.app.merchants.schema import BusinessView, NewPapers, PapersView
from backend.app.merchants.service import LIMITS, lock_merchant
from backend.app.merchants.telling import save_and_tell_owner
from backend.app.merchants.terms import Limits
from backend.app.notifications.service import Event

logger = get_logger()

# How each kind of file starts. Its name says nothing about what is in it
_STARTS = {
    b"\xff\xd8\xff": FileKind.JPG,
    b"\x89PNG\r\n\x1a\n": FileKind.PNG,
    b"%PDF-": FileKind.PDF,
}


def _registration_number(typed: str) -> str:
    """Older and newer ones look very different, so this only stops what can't be one"""
    number = " ".join(typed.upper().split())
    if not re.fullmatch(r"(?=.*[0-9])[A-Z0-9][A-Z0-9/ -]{4,29}", number):
        raise api_error(
            422,
            "This registration number doesn't look right",
            "Copy it from your certificate, like CS123456789",
        )
    return number


def _tin(typed: str) -> str:
    number = re.sub(r"[\s-]", "", typed).upper()
    if re.fullmatch(r"GHA[0-9]{10}", number):
        return f"GHA-{number[3:12]}-{number[12]}"
    if re.fullmatch(r"[A-Z][0-9]{10}", number):
        return number
    raise api_error(
        422,
        "This TIN doesn't look right",
        "It is a letter and 10 numbers, like C0001234567, or a Ghana Card number",
    )


def _kind_of(file: bytes) -> FileKind:
    if len(file) > settings.MAX_FILE_SIZE:
        raise too_large()
    for start, kind in _STARTS.items():
        if file.startswith(start):
            return kind
    raise api_error(
        422,
        "This file is not a JPG, PNG or PDF",
        "Take a photo of your certificate, or save it as a PDF",
    )


def too_large() -> HTTPException:
    return api_error(
        413,
        f"This file is larger than {settings.MAX_FILE_SIZE // 1024**2} MB",
        "Take a smaller photo, or save it as a PDF",
    )


async def send(
    member: MerchantMember,
    data: NewPapers,
    idempotency_key: str,
    session: AsyncSession,
) -> BusinessView:
    """The same key again returns what was sent the first time"""
    if not settings.ENCRYPTION_KEY:
        logger.error("ENCRYPTION_KEY is missing, so a business can't send its papers")
        raise api_error(
            503, "We can't take your papers right now", "Please try again later"
        )
    papers = Papers(
        merchant_id=member.merchant_id,
        sent_by=member.user_id,
        idempotency_key=idempotency_key,
        registration_number=encrypt(
            _registration_number(data.registration_number).encode()
        ),
        tin=encrypt(_tin(data.tin).encode()),
        file_kind=_kind_of(data.certificate),
    )
    # In a thread, because a large file would keep everyone else waiting
    content = await asyncio.to_thread(encrypt, data.certificate)

    shop = await lock_merchant(member.merchant_id, session)
    before = await latest(shop.id, session)
    if before and before.idempotency_key == idempotency_key:
        return view(shop, before)
    if before and before.status != PapersStatus.REFUSED:
        raise api_error(
            409, "We already have your papers", "Reload the page to see how it goes"
        )
    session.add(papers)
    await session.flush()  # the file points to it
    session.add(PapersFile(papers_id=papers.id, content=content))
    await session.commit()
    return view(shop, papers)


async def latest(merchant_id: uuid.UUID, session: AsyncSession) -> Papers | None:
    return (
        await session.exec(
            select(Papers)
            .where(Papers.merchant_id == merchant_id)
            .order_by(col(Papers.created_at).desc())
            .limit(1)
        )
    ).first()


def view(shop: Merchant, papers: Papers | None) -> BusinessView:
    return BusinessView(
        kind=shop.kind, papers=PapersView(**progress(papers)) if papers else None
    )


def progress(papers: Papers) -> dict:
    """What anyone who sees that a business is checked may know"""
    return {
        "status": papers.status,
        "sent_at": papers.created_at,
        "decided_at": papers.decided_at,
        "reason": papers.reason,
    }


async def shown_to(
    member: MerchantMember, shop: Merchant, session: AsyncSession
) -> BusinessView | None:
    """Only for who can send them"""
    if not allows(member, Permission.SEND_PAPERS):
        return None
    return view(shop, await latest(shop.id, session))


# For those who check them


async def list_waiting(session: AsyncSession) -> Sequence[Papers]:
    """Oldest first"""
    found = await session.exec(
        select(Papers)
        .where(Papers.status == PapersStatus.WAITING)
        .order_by(col(Papers.created_at), col(Papers.id))
    )
    return found.all()


async def find(papers_id: uuid.UUID, session: AsyncSession) -> Papers:
    papers = await session.get(Papers, papers_id)
    if papers is None:
        raise api_error(404, "These papers don't exist")
    return papers


def read(papers: Papers, encrypted: str) -> bytes | None:
    """Nothing when it was saved with another key"""
    try:
        return decrypt(encrypted)
    except InvalidToken:
        logger.error(f"ENCRYPTION_KEY can't read the papers {papers.id}")
        return None


async def has_file(papers: Papers, session: AsyncSession) -> bool:
    """Without loading it"""
    found = await session.exec(
        select(PapersFile.papers_id).where(PapersFile.papers_id == papers.id)
    )
    return found.first() is not None


async def read_file(papers: Papers, session: AsyncSession) -> bytes:
    file = await session.get(PapersFile, papers.id)
    if file is None:
        raise api_error(404, "This file was deleted")
    content = await asyncio.to_thread(read, papers, file.content)
    if content is None:
        raise api_error(
            503,
            "This file can't be read",
            "It was saved with another ENCRYPTION_KEY than the one in the settings",
        )
    return content


def check_waits(papers: Papers) -> None:
    """Needs the shop locked, so two decisions at once have one result"""
    if papers.status != PapersStatus.WAITING:
        raise api_error(
            409, "These papers were already decided about", "Reload the page to see it"
        )


def _decide(papers: Papers, status: PapersStatus, reason: str | None = None) -> None:
    check_waits(papers)
    papers.status = status
    papers.decided_at = utc_now()
    papers.reason = reason


def limits_when_approved(shop: Merchant) -> Limits:
    """Those of a business. Higher ones it already had stay"""
    now, standard = Limits.of(shop), Limits(**LIMITS[MerchantKind.BUSINESS])
    return Limits(
        max(now.payment_limit, standard.payment_limit),
        max(now.daily_limit, standard.daily_limit),
    )


async def approve(shop: Merchant, papers: Papers, session: AsyncSession) -> None:
    """Commits, and tells the owner. New payments are no longer partly held either"""
    _decide(papers, PapersStatus.APPROVED)
    limits = limits_when_approved(shop)
    shop.kind = MerchantKind.BUSINESS
    shop.payment_limit, shop.daily_limit = limits.payment_limit, limits.daily_limit

    def email(address: str) -> None:
        messages.send_business_approved_email(
            address, shop.business_name, limits.payment_limit, limits.daily_limit
        )

    await save_and_tell_owner(shop, Event.BUSINESS_APPROVED, email, session)


async def refuse(
    shop: Merchant, papers: Papers, reason: str, session: AsyncSession
) -> None:
    """Commits, and tells the owner, who can send them again"""
    _decide(papers, PapersStatus.REFUSED, reason)

    def email(address: str) -> None:
        messages.send_business_refused_email(address, shop.business_name, reason)

    await save_and_tell_owner(shop, Event.BUSINESS_REFUSED, email, session)
