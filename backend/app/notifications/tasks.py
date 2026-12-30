from backend.app.core.background import run
from backend.app.core.celery_app import celery_app
from backend.app.core.model_registry import load_models
from backend.app.notifications import news, service

load_models()


@celery_app.task(name="send_notification", ignore_result=True)
def send_notification_task(**details) -> None:
    run(service.deliver(**details))


@celery_app.task(name="forget_old_news", ignore_result=True)
def forget_old_news_task() -> None:
    run(news.forget_old_news())
