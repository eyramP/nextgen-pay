from backend.app.core.background import run
from backend.app.core.celery_app import celery_app
from backend.app.core.model_registry import load_models
from backend.app.moneycheck import service

load_models()


@celery_app.task(name="check_money", ignore_result=True)
def check_money_task() -> None:
    run(service.check_if_due())
