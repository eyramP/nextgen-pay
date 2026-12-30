from typing import Annotated

from fastapi import APIRouter, Depends, Request, status
from pydantic import ValidationError
from starlette.requests import ClientDisconnect

from backend.app.auth.deps import DbSession
from backend.app.core.config import settings
from backend.app.core.errors import api_error
from backend.app.core.idempotency import IdempotencyKey
from backend.app.merchants import papers
from backend.app.merchants.deps import require_permission
from backend.app.merchants.models import MerchantMember
from backend.app.merchants.permissions import Permission
from backend.app.merchants.schema import BusinessView, NewPapers
from backend.app.merchants.service import get_merchant

router = APIRouter(prefix="/merchants/{merchant_id}", tags=["merchants"])

CanSend = Annotated[MerchantMember, Depends(require_permission(Permission.SEND_PAPERS))]


async def new_papers(
    request: Request, member: CanSend, session: DbSession
) -> NewPapers:
    """Reads the request itself. FastAPI would take one of any size, from anyone, and its
    errors repeat what was sent"""
    # Base64 makes a file a third larger, and the numbers need a little too
    most = settings.MAX_FILE_SIZE * 4 // 3 + 10_000
    # Gives back the database connection. A photo can take minutes to arrive, and there
    # are only a few connections for everyone
    await session.commit()
    body = bytearray()
    try:
        async for part in request.stream():
            body += part
            if len(body) > most:
                raise papers.too_large()
    except ClientDisconnect:
        # Nobody hears this. It is only not to log an error, with what had arrived
        raise api_error(400, "The connection was lost")
    try:
        return NewPapers.model_validate_json(bytes(body))
    except ValidationError:
        raise api_error(
            422, "Something is missing", "Fill in both numbers and add your certificate"
        )


@router.get("/papers")
async def get_papers(member: CanSend, session: DbSession) -> BusinessView:
    shop = await get_merchant(member.merchant_id, session)
    return papers.view(shop, await papers.latest(shop.id, session))


@router.post("/papers", status_code=status.HTTP_201_CREATED)
async def send_papers(
    data: Annotated[NewPapers, Depends(new_papers)],
    member: CanSend,
    session: DbSession,
    idempotency_key: IdempotencyKey,
) -> BusinessView:
    return await papers.send(member, data, idempotency_key, session)
