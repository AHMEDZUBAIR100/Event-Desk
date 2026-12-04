from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.auth.token_service import prune_expired_refresh_tokens
from app.models.audit import AuditLog
from app.models.booking import Booking, BookingStatus
from app.models.event import Event, EventStatus
from app.models.notification import NotificationType
from app.models.user import User
from app.tasks.celery_app import celery_app
from app.tasks.notifications import deliver_notification_task
from app.tasks.utils import async_task_session, run_async


async def complete_finished_events(*, grace_hours: int = 4) -> int:
    """Mark published events whose start time passed ``grace_hours`` ago as completed."""
    now = datetime.now(UTC)
    cutoff = now - timedelta(hours=grace_hours)
    async with async_task_session() as db:
        events = list(
            (
                await db.execute(
                    select(Event)
                    .where(
                        Event.status == EventStatus.PUBLISHED,
                        Event.deleted_at.is_(None),
                        Event.starts_at <= cutoff,
                    )
                    .with_for_update(skip_locked=True)
                )
            )
            .scalars()
            .all()
        )
        if not events:
            return 0

        for ev in events:
            ev.status = EventStatus.COMPLETED
            ev.updated_at = now
            db.add(
                AuditLog(
                    actor_id=None,
                    action="EVENT_AUTO_COMPLETE",
                    entity_type="Event",
                    entity_id=ev.id,
                    metadata_json={
                        "old_status": EventStatus.PUBLISHED.value,
                        "new_status": EventStatus.COMPLETED.value,
                    },
                )
            )
        await db.commit()
        return len(events)


async def collect_upcoming_reminder_targets() -> list[tuple[str, str, str]]:
    """Return ``(user_id, event_id, event_title)`` pairs for events starting within 24 hours."""
    now = datetime.now(UTC)
    window_end = now + timedelta(hours=24)
    async with async_task_session() as db:
        stmt = (
            select(Booking.user_id, Event.id, Event.title)
            .join(Event, Booking.event_id == Event.id)
            .join(User, Booking.user_id == User.id)
            .where(
                Event.status == EventStatus.PUBLISHED,
                Event.deleted_at.is_(None),
                Event.starts_at > now,
                Event.starts_at <= window_end,
                Booking.status == BookingStatus.CONFIRMED,
                Booking.deleted_at.is_(None),
                User.deleted_at.is_(None),
                User.is_active.is_(True),
            )
            .distinct()
        )
        rows = (await db.execute(stmt)).all()
        return [(str(uid), str(eid), str(title)) for uid, eid, title in rows]


async def prune_expired_tokens(*, older_than_days: int = 7) -> int:
    """Delete refresh tokens expired for more than ``older_than_days`` days."""
    async with async_task_session() as db:
        deleted = await prune_expired_refresh_tokens(db, older_than_days=older_than_days)
        await db.commit()
        return deleted


@celery_app.task(
    bind=True,
    name="app.tasks.maintenance.complete_finished_events",
    autoretry_for=(SQLAlchemyError, OSError),
    retry_backoff=True,
    max_retries=3,
)
def complete_finished_events_task(self: Any, *, grace_hours: int = 4) -> int:
    """Celery Beat task to auto-complete finished published events."""
    return int(run_async(complete_finished_events(grace_hours=grace_hours)))


@celery_app.task(
    bind=True,
    name="app.tasks.maintenance.send_event_reminders",
    autoretry_for=(SQLAlchemyError, OSError),
    retry_backoff=True,
    max_retries=3,
)
def send_event_reminders_task(self: Any) -> int:
    """Celery Beat task to dispatch 24-hour event reminder notifications."""
    targets = run_async(collect_upcoming_reminder_targets())
    for user_id, event_id, event_title in targets:
        deliver_notification_task.delay(
            user_id=user_id,
            notification_type=NotificationType.EVENT_REMINDER.value,
            title=f"Reminder: {event_title} starts soon",
            body=f"'{event_title}' starts within the next 24 hours.",
            data={
                "event_id": event_id,
                "event_title": event_title,
                "dedupe_key": f"event_reminder:{event_id}",
            },
        )
    return len(targets)


@celery_app.task(
    bind=True,
    name="app.tasks.maintenance.prune_expired_refresh_tokens",
    autoretry_for=(SQLAlchemyError, OSError),
    retry_backoff=True,
    max_retries=3,
)
def prune_expired_refresh_tokens_task(self: Any, *, older_than_days: int = 7) -> int:
    """Celery Beat task to prune refresh tokens expired for >7 days."""
    return int(run_async(prune_expired_tokens(older_than_days=older_than_days)))
