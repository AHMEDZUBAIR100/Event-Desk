from celery import Celery
from celery.schedules import crontab

from app.core.config import settings

celery_app = Celery(
    "eventdesk",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_always_eager=settings.CELERY_TASK_ALWAYS_EAGER,
    task_eager_propagates=settings.CELERY_TASK_EAGER_PROPAGATES,
    broker_connection_retry_on_startup=False,
    broker_transport_options={"socket_connect_timeout": 2, "socket_timeout": 2},
    imports=("app.tasks.notifications", "app.tasks.maintenance"),
    beat_schedule={
        "send-event-reminders-hourly": {
            "task": "app.tasks.maintenance.send_event_reminders",
            "schedule": crontab(minute=0),
        },
        "complete-finished-events-hourly": {
            "task": "app.tasks.maintenance.complete_finished_events",
            "schedule": crontab(minute=15),
        },
        "prune-expired-refresh-tokens-daily": {
            "task": "app.tasks.maintenance.prune_expired_refresh_tokens",
            "schedule": crontab(hour=3, minute=0),
        },
    },
)
