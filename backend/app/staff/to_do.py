"""What waits for someone on our staff, on their To do page and behind the bell.

Always read from the records themselves, for their role now. Only which ones they saw is
saved, so what a colleague finished is gone by itself, and what comes back is new again.
"""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy.dialects.postgresql import insert
from sqlmodel import col, delete, select
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.app.auth.models import User
from backend.app.core.money import cedis
from backend.app.payouts.holidays import NOVEMBER, to_confirm
from backend.app.staff import changes, money, papers
from backend.app.staff.holidays import KEEPERS
from backend.app.staff.models import ChangeKind, SeenToDo
from backend.app.staff.payouts import list_to_check
from backend.app.staff.schema import Bell, BellLine, ChangeView, MoneyProblem, ToDo


async def get(user: User, session: AsyncSession) -> ToDo:
    waiting, mine = await changes.for_person(user, session)
    has_money = user.staff_role in money.READERS
    has_holidays = user.staff_role in KEEPERS
    to_do = ToDo(
        businesses=await papers.list_to_check(user, session),
        payouts=await list_to_check(user, session),
        money=await money.problems(session) if has_money else [],
        holidays=await to_confirm(session) if has_holidays else None,
        waiting=waiting,
        mine=mine,
    )
    to_do.ids = [line.id for line in _lines(to_do)]
    return to_do


async def bell(user: User, session: AsyncSession) -> Bell:
    lines = _lines(await get(user, session))
    ids = {line.id for line in lines}
    seen = set(
        await session.exec(select(SeenToDo.item).where(SeenToDo.user_id == user.id))
    )
    if gone := seen - ids:
        await session.exec(
            delete(SeenToDo).where(
                col(SeenToDo.user_id) == user.id, col(SeenToDo.item).in_(gone)
            )
        )
        await session.commit()
    for line in lines:
        line.new = line.id not in seen
    return Bell(news=lines)


async def see(user: User, ids: list[str], session: AsyncSession) -> None:
    """Only what waits for them now is saved"""
    to_do = await get(user, session)
    if seen := set(ids) & set(to_do.ids):
        await session.exec(
            insert(SeenToDo)
            .values([{"user_id": user.id, "item": item} for item in sorted(seen)])
            .on_conflict_do_nothing()
        )
        await session.commit()


# Before the name of the shop or colleague
_ASKED = {
    ChangeKind.COLLEAGUE: "New colleague: {}",
    ChangeKind.ROLE: "Another role for {}",
    ChangeKind.CONTINUE: "Let {} continue",
    ChangeKind.FEE: "Another fee for {}",
    ChangeKind.LIMITS: "New limits for {}",
}


def _lines(to_do: ToDo) -> list[BellLine]:
    """Newest first. Without what waits for a colleague"""
    lines = [
        BellLine(
            id=str(payout.id),
            title=f"Payout of {cedis(payout.amount)} to {payout.shop.business_name}",
            path=_card(payout.id),
            simulated=payout.simulated,
            created_at=payout.created_at,
        )
        for payout in to_do.payouts
        if not payout.approved_by_me
    ]
    lines += [
        BellLine(
            id=str(business.id),
            title=f"Business papers of {business.shop.business_name}",
            path=f"/staff/shops/{business.shop.id}",
            created_at=business.sent_at,
        )
        for business in to_do.businesses
    ]
    lines += [_asked(change) for change in to_do.waiting]
    for problem in to_do.money:
        lines += _money(problem)
    if year := to_do.holidays:
        lines.append(
            BellLine(
                id=f"holidays-{year}",
                title=f"Confirm the holidays of {year}",
                path=f"/staff/holidays?year={year}",
                created_at=datetime(year - 1, NOVEMBER, 1, tzinfo=UTC),
            )
        )
    return sorted(lines, key=lambda line: line.created_at, reverse=True)


def _card(id: uuid.UUID | str) -> str:
    """Opens the To do page at this one"""
    return f"/staff?show={id}"


def _asked(change: ChangeView) -> BellLine:
    name = change.shop.business_name if change.shop else change.colleague
    return BellLine(
        id=str(change.id),
        title=_ASKED[change.kind].format(name),
        path=_card(change.id),
        created_at=change.at,
    )


def _money(problem: MoneyProblem) -> list[BellLine]:
    name = "The simulator" if problem.simulated else problem.provider
    lines = []
    if check := problem.check:
        more = "more" if check.difference > 0 else "less"
        lines.append(
            BellLine(
                # The next check that finds the same is no news
                id=f"difference-{problem.provider}-{check.difference}",
                problem=True,
                title=f"{name} holds {cedis(abs(check.difference))} {more} than our "
                "ledger says",
                path="/staff/money",
                simulated=problem.simulated,
                created_at=check.checked_at,
            )
        )
    if problem.late_since:
        id = f"late-{problem.provider}"
        what = (
            "payment, refund or payout"
            if problem.late == 1
            else "payments, refunds or payouts"
        )
        lines.append(
            BellLine(
                id=id,
                title=f"{name} hasn't said how {problem.late} {what} ended",
                path=_card(id),
                simulated=problem.simulated,
                created_at=problem.late_since + timedelta(days=1),
            )
        )
    return lines
