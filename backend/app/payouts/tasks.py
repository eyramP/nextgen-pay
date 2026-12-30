from backend.app.core.background import Lock, only_one, run
from backend.app.core.celery_app import celery_app
from backend.app.core.model_registry import load_models
from backend.app.payouts import payday

load_models()


async def check_payouts() -> None:
    async with only_one(Lock.CHECK_PAYOUTS) as free:
        if free:
            await payday.check_sent_payouts()


@celery_app.task(name="pay_shops", ignore_result=True)
def pay_shops_task() -> None:
    run(pay_shops())


async def pay_shops() -> None:
    await payday.pay_if_due()


@celery_app.task(name="check_sent_payouts", ignore_result=True)
def check_sent_payouts_task() -> None:
    run(check_payouts())
