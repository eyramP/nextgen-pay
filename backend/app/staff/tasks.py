from backend.app.core.background import run
from backend.app.core.celery_app import celery_app
from backend.app.core.model_registry import load_models

load_models()


@celery_app.task(name="email_staff", ignore_result=True)
def email_staff_task() -> None:
    # Not above: signing in needs the email task, which loads this file
    from backend.app.staff.morning import email_if_due

    run(email_if_due())
