from backend.app.core.background import run
from backend.app.core.celery_app import celery_app
from backend.app.core.model_registry import load_models
from backend.app.merchants.old_files import forget_refused_files

load_models()


@celery_app.task(name="forget_refused_files", ignore_result=True)
def forget_refused_files_task() -> None:
    run(forget_refused_files())
