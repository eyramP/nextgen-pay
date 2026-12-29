import asyncio

from sqlalchemy import func
from sqlmodel import select

from backend.app.core.celery_app import celery_app
from backend.app.core.db import async_session
from backend.app.core.model_registry import load_models
from backend.app.payments.service import check_pending_payments

load_models()

# One event loop for the life of the worker process, because database
# connections only work on the loop that opened them
_runner = asyncio.Runner()

# Any number, as long as no other lock uses it
ROUND_LOCK = 1


async def run_one_round() -> bool:
    """One round at a time, so a slow provider cannot keep every worker busy.

    The database drops the lock when the transaction ends or the worker dies.
    """
    async with async_session() as session:
        lock = await session.exec(select(func.pg_try_advisory_xact_lock(ROUND_LOCK)))
        if not lock.one():
            return False
        await check_pending_payments()
    return True


@celery_app.task(name="check_pending_payments", ignore_result=True)
def check_pending_payments_task() -> None:
    _runner.run(run_one_round())
