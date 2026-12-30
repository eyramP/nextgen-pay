"""Finding and opening any shop, to help it. Nothing here can take its money, make a
refund or sign in as the shop. Every search and every opened shop is in the log before
anything is shown. The list is not, so it holds nothing private."""

import re
import uuid
from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.app.auth.deps import CurrentSession, DbSession
from backend.app.auth.models import StaffRole, User, utc_now
from backend.app.auth.service import full_names
from backend.app.core.errors import api_error
from backend.app.ledger.service import merchant_balance
from backend.app.merchants import pausing
from backend.app.merchants import service as merchants
from backend.app.merchants.models import Merchant, MerchantRole, Paused
from backend.app.payments import refunds
from backend.app.payments.schema import PaymentPage, PaymentView
from backend.app.payments.service import list_payments, shops_by_reference
from backend.app.payments.simulator import SIMULATOR
from backend.app.payouts import payday
from backend.app.payouts.schema import PayoutAccountView, PayoutPage, PayoutView
from backend.app.payouts.service import get_accounts
from backend.app.staff import changes, log, papers
from backend.app.staff.activity import record, without_private_parts
from backend.app.staff.deps import require_staff
from backend.app.staff.models import Activity, ChangeKind, Event, ShopNote
from backend.app.staff.schema import (
    AskOrDo,
    FoundShop,
    FoundShops,
    ListedShop,
    ListedShops,
    LogPage,
    NewFee,
    NewLimits,
    NewNote,
    NewPause,
    Note,
    Notes,
    Search,
    ShopPage,
    ShopRefund,
    ShopRefunds,
    ShopState,
    StaffPause,
    TeamMember,
)

router = APIRouter(prefix="/staff/shops", tags=["staff"])

# Finance only when it was refusing a payout that paused it
can_continue = Depends(
    require_staff(StaffRole.COMPLIANCE, StaffRole.ADMIN, StaffRole.FINANCE)
)
can_change_fee = Depends(require_staff(StaffRole.FINANCE, StaffRole.ADMIN))
can_change_limits = Depends(require_staff(StaffRole.COMPLIANCE, StaffRole.ADMIN))
CanPause = Annotated[
    User, Depends(require_staff(StaffRole.COMPLIANCE, StaffRole.ADMIN))
]
AnyStaff = Annotated[User, Depends(require_staff(*StaffRole))]
Limit = Annotated[int, Query(ge=1, le=100)]
Line = Annotated[int | None, Query(ge=1, lt=2**63)]

PAGE_SIZE = 25
# The lists on a shop's page belong to one visit for this long
VISIT = timedelta(hours=1)


def _searched(text: str) -> str:
    """For the log"""
    if "@" in text:
        return f"{text.split('@')[0][:2]}••• (an email)"  # also when it has spaces
    if re.fullmatch(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", text.lower()):
        return text  # a payment's reference
    return without_private_parts(text, shortest=7)


@router.get("")
async def list_shops(
    user: AnyStaff,
    session: DbSession,
    show: merchants.Show = merchants.Show.ALL,
    before: uuid.UUID | None = None,
) -> ListedShops:
    found, next = await merchants.list_shops(show, before, PAGE_SIZE, session)
    return ListedShops(
        shops=[
            ListedShop(
                id=shop.id,
                code=shop.code,
                business_name=shop.business_name,
                created_at=shop.created_at,
                paused=shop.paused,
                papers_wait=papers_wait,
            )
            for shop, papers_wait in found
        ],
        next=next,
    )


@router.post("/search")
async def search(data: Search, user: AnyStaff, session: DbSession) -> FoundShops:
    record(
        user.id,
        Event.SHOP_SEARCHED,
        session,
        detail=_searched(data.text),
    )
    await session.commit()
    found, next = await merchants.search(
        data.text, shops_by_reference(data.text), data.after, PAGE_SIZE, session
    )
    owners = await merchants.list_team(
        [shop.id for shop in found], session, MerchantRole.OWNER
    )
    return FoundShops(
        shops=[
            FoundShop(
                id=shop.id,
                code=shop.code,
                business_name=shop.business_name,
                owners=[
                    owner.email
                    for member, owner in owners
                    if member.merchant_id == shop.id
                ],
            )
            for shop in found
        ],
        next=next,
    )


async def _find(merchant_id: uuid.UUID, session: AsyncSession) -> Merchant:
    shop = await merchants.find_merchant(merchant_id, session)
    if shop is None:
        raise api_error(404, "Shop not found")
    return shop


async def _save_visit(user: User, shop: Merchant, session: AsyncSession) -> None:
    record(user.id, Event.SHOP_OPENED, session, merchant_id=shop.id)
    await session.commit()


async def visited(
    merchant_id: uuid.UUID, user: AnyStaff, session: DbSession
) -> Merchant:
    """For the lists on a shop's page, which someone could also ask for without it"""
    shop = await _find(merchant_id, session)
    visit = await session.exec(
        select(Activity.id)
        .where(
            Activity.user_id == user.id,
            Activity.merchant_id == shop.id,
            Activity.event == Event.SHOP_OPENED.value,
            col(Activity.created_at) > utc_now() - VISIT,
        )
        .limit(1)
    )
    if visit.first() is None:
        await _save_visit(user, shop, session)
    return shop


Visited = Annotated[Merchant, Depends(visited)]


@router.get("/{merchant_id}")
async def open_shop(
    merchant_id: uuid.UUID, user: AnyStaff, session: DbSession
) -> ShopPage:
    shop = await _find(merchant_id, session)
    await _save_visit(user, shop, session)
    account, change = await get_accounts(shop.id, session)
    return ShopPage(
        **shop.model_dump(exclude=set(ShopState.model_fields)),
        balance=await merchant_balance(shop.id, session),
        team=[
            TeamMember(
                name=f"{person.first_name} {person.last_name}",
                email=person.email,
                role=member.role,
                status=person.status,
            )
            for member, person in await merchants.list_team([shop.id], session)
        ],
        account=PayoutAccountView.of(account) if account else None,
        change=PayoutAccountView.of(change) if change else None,
        papers=await papers.of_shop(shop.id, user, session),
        **(await _state(shop, session)).model_dump(),
    )


async def _state(shop: Merchant, session: AsyncSession) -> ShopState:
    pause = (
        StaffPause(
            level=shop.paused,
            reason=shop.pause_reason,
            about_fraud=shop.pause_about_fraud,
            at=shop.paused_at,
            by_check=shop.pause_by_check,
        )
        if shop.paused != Paused.NOTHING
        else None
    )
    waiting = await changes.waiting_for_shop(shop, session)
    return ShopState(
        pause=pause,
        fee_bps=shop.fee_bps,
        payment_limit=shop.payment_limit,
        daily_limit=shop.daily_limit,
        request=waiting.get(ChangeKind.CONTINUE),
        fee_request=waiting.get(ChangeKind.FEE),
        limits_request=waiting.get(ChangeKind.LIMITS),
    )


@router.post("/{merchant_id}/pause")
async def pause_shop(
    merchant_id: uuid.UUID, data: NewPause, user: CanPause, session: DbSession
) -> ShopState:
    await _find(merchant_id, session)
    shop = await merchants.lock_merchant(merchant_id, session)
    level = Paused(data.level)
    pausing.pause(shop, level, data.reason, data.about_fraud)
    what = "Payouts" if level == Paused.PAYOUTS else "Payouts and new payments"
    fraud = ", about fraud" if data.about_fraud else ""
    record(
        user.id,
        Event.SHOP_PAUSED,
        session,
        merchant_id=shop.id,
        detail=without_private_parts(f"{what}{fraud}. {data.reason}"),
    )
    await pausing.save_and_tell_owner(shop, session)
    return await _state(shop, session)


@router.post(
    "/{merchant_id}/continue",
    status_code=status.HTTP_201_CREATED,
    dependencies=[can_continue],
)
async def let_continue(
    merchant_id: uuid.UUID, data: AskOrDo, signed_in: CurrentSession, session: DbSession
) -> ShopState:
    """A colleague has to approve it, but not for an admin. The same for the other two"""
    await _find(merchant_id, session)
    shop = await changes.let_continue(*signed_in, merchant_id, data, session)
    return await _state(shop, session)


@router.post(
    "/{merchant_id}/fee",
    status_code=status.HTTP_201_CREATED,
    dependencies=[can_change_fee],
)
async def change_fee(
    merchant_id: uuid.UUID, data: NewFee, signed_in: CurrentSession, session: DbSession
) -> ShopState:
    await _find(merchant_id, session)
    shop = await changes.change_fee(*signed_in, merchant_id, data, session)
    return await _state(shop, session)


@router.post("/{merchant_id}/limits", dependencies=[can_change_limits])
async def change_limits(
    merchant_id: uuid.UUID,
    data: NewLimits,
    signed_in: CurrentSession,
    session: DbSession,
) -> ShopState:
    """For everyone at once when neither goes up"""
    await _find(merchant_id, session)
    shop = await changes.change_limits(*signed_in, merchant_id, data, session)
    return await _state(shop, session)


@router.get("/{merchant_id}/payments")
async def get_payments(
    shop: Visited,
    session: DbSession,
    limit: Limit = 25,
    before: uuid.UUID | None = None,
) -> PaymentPage:
    found, next = await list_payments(shop.id, limit, before, None, None, session)
    return PaymentPage(
        payments=[PaymentView.model_validate(p, from_attributes=True) for p in found],
        next=next,
    )


@router.get("/{merchant_id}/payouts")
async def get_payouts(
    shop: Visited,
    session: DbSession,
    limit: Limit = 25,
    before: uuid.UUID | None = None,
) -> PayoutPage:
    found, next = await payday.list_payouts(shop.id, limit, before, session)
    return PayoutPage(payouts=[PayoutView.of(*p) for p in found], next=next)


@router.get("/{merchant_id}/refunds")
async def get_refunds(
    shop: Visited,
    session: DbSession,
    limit: Limit = 25,
    before: uuid.UUID | None = None,
) -> ShopRefunds:
    found, next = await refunds.list_for_shop(shop.id, limit, before, session)
    names = await full_names({r.made_by for r, _ in found if r.made_by}, session)
    return ShopRefunds(
        refunds=[
            ShopRefund(
                **refund.model_dump(exclude={"made_by"}),
                made_by=names.get(refund.made_by),
                simulated=refund.provider == SIMULATOR,
                customer_phone=payment.customer_phone,
                card_brand=payment.card_brand,
                card_last4=payment.card_last4,
            )
            for refund, payment in found
        ],
        next=next,
    )


@router.get("/{merchant_id}/activity")
async def get_activity(
    shop: Visited, session: DbSession, limit: Limit = 25, before: Line = None
) -> LogPage:
    """What our staff did with this shop"""
    return await log.get_page(session, shop=shop.id, before=before, limit=limit)


@router.get("/{merchant_id}/notes")
async def get_notes(
    shop: Visited, session: DbSession, limit: Limit = 25, before: Line = None
) -> Notes:
    query = select(ShopNote).where(ShopNote.merchant_id == shop.id)
    if before:
        query = query.where(col(ShopNote.id) < before)
    found = (
        await session.exec(query.order_by(col(ShopNote.id).desc()).limit(limit + 1))
    ).all()
    page = found[:limit]
    names = await full_names({note.user_id for note in page}, session)
    return Notes(
        notes=[_note(note, names[note.user_id]) for note in page],
        next=page[-1].id if len(found) > limit else None,
    )


@router.post("/{merchant_id}/notes", status_code=status.HTTP_201_CREATED)
async def add_note(
    merchant_id: uuid.UUID, data: NewNote, user: AnyStaff, session: DbSession
) -> Note:
    shop = await _find(merchant_id, session)
    note = ShopNote(merchant_id=shop.id, user_id=user.id, text=data.text)
    session.add(note)
    record(user.id, Event.NOTE_ADDED, session, merchant_id=shop.id)
    await session.commit()
    return _note(note, f"{user.first_name} {user.last_name}")


def _note(note: ShopNote, by: str) -> Note:
    return Note(id=note.id, text=note.text, by=by, at=note.created_at)
