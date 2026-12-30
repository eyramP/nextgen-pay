"""For jobs that run by themselves, in the Celery workers"""

import asyncio
from collections.abc import AsyncIterator, Coroutine
from contextlib import asynccontextmanager
from enum import IntEnum
from typing import Any

from sqlalchemy import func
from sqlmodel import select

from backend.app.core.db import async_session

# One event loop for the life of the worker process, because database
# connections only work on the loop that opened them
_runner = asyncio.Runner()


def run(job: Coroutine[Any, Any, Any]) -> None:
    _runner.run(job)


class Lock(IntEnum):
    CHECK_PAYMENTS = 1
    PAY_SHOPS = 2
    CHECK_PAYOUTS = 3
    CHECK_MONEY = 4
    HOLIDAYS = 5
    STAFF_ROLES = 6
    EMAIL_STAFF = 7


@asynccontextmanager
async def only_one(lock: Lock) -> AsyncIterator[bool]:
    """False when this job is already running somewhere.

    The database drops the lock when the transaction ends or the worker dies.
    """
    async with async_session() as session:
        taken = await session.exec(select(func.pg_try_advisory_xact_lock(lock.value)))
        yield taken.one()
