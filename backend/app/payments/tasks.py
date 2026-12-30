import asyncio

from backend.app.core.background import Lock, only_one, run
from backend.app.core.celery_app import celery_app
from backend.app.core.model_registry import load_models
from backend.app.payments.refunds import check_sent_refunds, forget_followers
from backend.app.payments.service import check_pending_payments

load_models()


async def run_one_round() -> bool:
    """One round at a time, so a slow provider cannot keep every worker busy."""
    async with only_one(Lock.CHECK_PAYMENTS) as free:
        if free:
            await asyncio.gather(check_pending_payments(), check_sent_refunds())
    return free


@celery_app.task(name="check_pending_payments", ignore_result=True)
def check_pending_payments_task() -> None:
    run(run_one_round())


@celery_app.task(name="forget_followers", ignore_result=True)
def forget_followers_task() -> None:
    run(forget_followers())
