"""Whether the money adds up, for finance and admins"""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.app.auth.deps import DbSession
from backend.app.auth.models import StaffRole
from backend.app.moneycheck import service as moneycheck
from backend.app.moneycheck.models import MoneyCheck
from backend.app.payments.simulator import SIMULATOR
from backend.app.staff.deps import require_staff
from backend.app.staff.schema import MoneyChecks, MoneyCheckView, MoneyProblem

router = APIRouter(prefix="/staff/money-checks", tags=["staff"])

READERS = (StaffRole.FINANCE, StaffRole.ADMIN)


@router.get("", dependencies=[Depends(require_staff(*READERS))])
async def get_checks(
    session: DbSession, before: Annotated[date | None, Query()] = None
) -> MoneyChecks:
    checks, next = await moneycheck.results(before, session)
    return MoneyChecks(checks=[_view(check) for check in checks], next=next)


async def problems(session: AsyncSession) -> list[MoneyProblem]:
    return [
        MoneyProblem(
            provider=problem.provider,
            simulated=problem.provider == SIMULATOR,
            check=problem.check and _view(problem.check),
            late=len(problem.late),
            late_since=min(problem.late, default=None),
        )
        for problem in await moneycheck.problems(session)
    ]


def _view(check: MoneyCheck) -> MoneyCheckView:
    return MoneyCheckView(
        id=f"{check.day} {check.provider}",
        day=check.day,
        provider=check.provider,
        simulated=check.provider == SIMULATOR,
        checked_at=check.checked_at,
        held=check.held,
        recorded=check.recorded,
        difference=check.held - check.recorded,
    )
