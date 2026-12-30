from celery import Celery

from backend.app.core.config import settings

redis_url = f"redis://{settings.REDIS_HOST}:{settings.REDIS_PORT}/{settings.REDIS_DB}"

broker_url = f"amqp://{settings.RABBITMQ_USER}:{settings.RABBITMQ_PASSWORD}@{settings.RABBITMQ_HOST}:{settings.RABBITMQ_PORT}//"

celery_app = Celery(
    "worker",
    broker=broker_url,
    backend=redis_url,
)

celery_app.conf.update(
    broker_url=broker_url,
    result_backend=redis_url,
    task_serializer="json",
    task_track_started=True,
    result_serializer="json",
    accept_content=["application/json"],
    result_backend_max_retries=10,
    task_send_sent_event=True,
    result_extended=False,  # True would store OTPs in Redis
    result_backend_always_retry=True,
    result_expires=3600,
    task_time_limit=5 * 60,
    task_soft_time_limit=5 * 60,
    worker_send_task_events=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_default_retry_delay=300,
    task_max_retries=3,
    task_default_queue="nextgen_tasks",
    task_create_missing_queues=True,
    worker_max_tasks_per_child=1000,
    # KB. The app alone needs about 110,000, and a lower limit restarts every worker
    # process after each task
    worker_max_memory_per_child=300_000,
    worker_log_format="[%(asctime)s: %(levelname)s/%(processName)s] %(message)s",
    worker_task_log_format="[%(asctime)s: %(levelname)s/%(processName)s][%(task_name)s(%(task_id)s)] %(message)s",
)

celery_app.conf.beat_schedule = {
    "check-pending-payments": {
        "task": "check_pending_payments",
        "schedule": 5.0,
        # Skipped when the workers are busy, rather than piling up
        "options": {"expires": 5},
    },
    # Looks at the clock itself, so payouts still go out after a late start
    "pay-shops": {
        "task": "pay_shops",
        "schedule": 60.0,
        "options": {"expires": 60},
    },
    "check-sent-payouts": {
        "task": "check_sent_payouts",
        "schedule": 10.0,
        "options": {"expires": 10},
    },
    # Looks at the clock itself too. The other rounds try again without an answer
    "check-money": {
        "task": "check_money",
        "schedule": 600.0,
        "options": {"expires": 600},
    },
    # Looks at the clock itself as well
    "email-staff": {
        "task": "email_staff",
        "schedule": 60.0,
        "options": {"expires": 60},
    },
    # Customers' devices, once nothing more can happen to their payment
    "forget-followers": {
        "task": "forget_followers",
        "schedule": 3600.0,
        "options": {"expires": 3600},
    },
    "forget-old-news": {
        "task": "forget_old_news",
        "schedule": 3600.0,
        "options": {"expires": 3600},
    },
    # Certificates of businesses we refused a while ago
    "forget-refused-files": {
        "task": "forget_refused_files",
        "schedule": 3600.0,
        "options": {"expires": 3600},
    },
}

# Task arguments hold OTPs, so keep them out of events and Flower
celery_app.amqp.argsrepr_maxsize = 1
celery_app.amqp.kwargsrepr_maxsize = 1

celery_app.autodiscover_tasks(
    packages=[
        "backend.app.core.tasks",
        "backend.app.merchants",
        "backend.app.moneycheck",
        "backend.app.notifications",
        "backend.app.payments",
        "backend.app.payouts",
        "backend.app.staff",
    ],
    related_name="tasks",
    force=True,
)
