"""Background jobs. Beat schedules the daily reminder engine and expiry scan for every active company."""
from celery import Celery
from celery.schedules import crontab
from app.core.config import get_settings

celery = Celery("transportos", broker=get_settings().redis_url, backend=get_settings().redis_url)
celery.conf.update(timezone="Asia/Kolkata", task_acks_late=True, task_reject_on_worker_lost=True,
                   worker_prefetch_multiplier=1)
celery.conf.beat_schedule = {
    "reminder-engine-daily": {"task": "app.workers.tasks.run_all_reminders", "schedule": crontab(hour=10, minute=0)},
    "expiry-scan-daily": {"task": "app.workers.tasks.expiry_scan", "schedule": crontab(hour=8, minute=30)},
    "delay-scan": {"task": "app.workers.tasks.delay_scan", "schedule": crontab(minute="*/15")},
}
celery.autodiscover_tasks(["app.workers"])
