import asyncio

from backend.app.core.celery_app import celery_app
from backend.app.core.model_registry import load_models
from backend.app.core.rate_limit import redis_client
from backend.app.payments.service import check_pending_payments

load_models()

# One event loop for the life of the worker process, because database
# connections only work on the loop that opened them
_runner = asyncio.Runner()


LOCK = "lock:check-pending-payments"
# Frees itself if a worker dies. Longer than the slowest round of checks
LOCK_SECONDS = 120


async def run_one_round() -> bool:
    """One round at a time, so a slow provider cannot keep every worker busy"""
    if not await redis_client.set(LOCK, 1, nx=True, ex=LOCK_SECONDS):
        return False
    try:
        await check_pending_payments()
    finally:
        await redis_client.delete(LOCK)
    return True


@celery_app.task(name="check_pending_payments", ignore_result=True)
def check_pending_payments_task() -> None:
    _runner.run(run_one_round())
