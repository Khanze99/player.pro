"""Celery: вынос пересчёта DailyMetric из процесса API (docs/plan-celery-recalc.md).

Брокер и result backend — тот же Redis, что и для OTP, но отдельные логические БД.
Ночной прогон ставит Celery Beat (сервис `beat` в docker-compose), а не asyncio-цикл
внутри uvicorn, как было раньше.
"""

from celery import Celery
from celery.schedules import crontab
from celery.signals import worker_process_init, worker_process_shutdown

from app.config import settings
from app.core import task_metrics
from app.tasks import runtime

celery_app = Celery(
    "playerpro",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
    include=["app.tasks.analytics_tasks", "app.tasks.notification_tasks", "app.tasks.lead_tasks"],
)

celery_app.conf.update(
    task_always_eager=settings.celery_task_always_eager,
    task_eager_propagates=settings.celery_task_always_eager,
    task_store_eager_result=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    task_default_queue="playerpro",
    result_expires=24 * 3600,
    timezone="UTC",
    enable_utc=True,
    broker_connection_retry_on_startup=True,
    worker_max_tasks_per_child=200,
)

# Колокольчик (docs/plan-notifications.md): напоминания и чистка старых уведомлений.
# Отдельно от nightly_recalc_enabled: выключение пересчёта не должно глушить напоминания.
_beat_schedule: dict = {
    "leads-outbox": {
        "task": "app.tasks.lead_tasks.deliver",
        "schedule": crontab(minute="*"),
    },
    "notifications-rpe-reminders": {
        "task": "app.tasks.notification_tasks.rpe_reminders",
        "schedule": crontab(minute="*/10"),
    },
    "notifications-wellness-reminders": {
        "task": "app.tasks.notification_tasks.wellness_reminders",
        "schedule": crontab(minute="*/15"),
    },
    "notifications-birthdays": {
        "task": "app.tasks.notification_tasks.birthdays",
        "schedule": crontab(minute="*/15"),
    },
    "notifications-cleanup": {
        "task": "app.tasks.notification_tasks.cleanup",
        "schedule": crontab(hour=3, minute=30),
    },
}
if settings.nightly_recalc_enabled:
    _beat_schedule["nightly-recalc-all"] = {
        "task": "app.tasks.analytics_tasks.recalc_all",
        "schedule": crontab(hour=settings.nightly_recalc_hour_utc, minute=0),
    }
celery_app.conf.beat_schedule = _beat_schedule

if settings.metrics_port:
    task_metrics.connect()


@worker_process_init.connect
def _init_worker_runtime(**_kwargs):
    # После fork унаследованные loop/движок нерабочие — поднимаем свои в этом процессе.
    runtime.reset()
    runtime.ensure_loop()


@worker_process_shutdown.connect
def _shutdown_worker_runtime(**_kwargs):
    runtime.shutdown()
