import logging
import smtplib
import uuid
from email.message import EmailMessage
from typing import Any

from sqlalchemy import select

from app.core.config import settings
from app.models.booking import Booking, BookingStatus
from app.models.notification import NotificationType
from app.models.user import User
from app.notifications import service as notification_service
from app.realtime.pubsub import publish_user_notification_sync
from app.tasks.celery_app import celery_app
from app.tasks.utils import async_task_session, run_async

logger = logging.getLogger(__name__)


def send_email_notification(*, to_email: str, subject: str, body: str) -> bool:
    """Best-effort SMTP email delivery (e.g. Mailpit in development)."""
    if not settings.SMTP_ENABLED:
        return False

    message = EmailMessage()
    message["From"] = f"{settings.EMAILS_FROM_NAME} <{settings.EMAILS_FROM_EMAIL}>"
    message["To"] = to_email
    message["Subject"] = subject
    message.set_content(body)

    try:
        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=5) as smtp:
            if settings.SMTP_USER and settings.SMTP_PASSWORD:
                smtp.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            smtp.send_message(message)
        return True
    except (OSError, smtplib.SMTPException) as exc:
        logger.warning("SMTP delivery failed for %s: %s", to_email, exc)
        return False


async def _create_notification_for_active_user(
    *,
    user_id: uuid.UUID,
    notification_type: NotificationType,
    title: str,
    body: str,
    data: dict[str, Any],
) -> tuple[dict[str, Any], str] | None:
    """Create the notification row if the target user is active and non-deleted."""
    async with async_task_session() as db:
        user = (
            await db.execute(
                select(User).where(
                    User.id == user_id,
                    User.deleted_at.is_(None),
                    User.is_active.is_(True),
                )
            )
        ).scalar_one_or_none()
        if user is None:
            return None

        notification = await notification_service.create_notification(
            db,
            user_id=user.id,
            notification_type=notification_type,
            title=title,
            body=body,
            data=data,
            commit=True,
        )
        payload: dict[str, Any] = {
            "id": str(notification.id),
            "user_id": str(notification.user_id),
            "type": notification.type.value,
            "title": notification.title,
            "body": notification.body,
            "is_read": notification.is_read,
            "data": notification.data,
            "created_at": notification.created_at.isoformat(),
        }
        return payload, user.email


async def _find_active_booked_user_ids(event_id: uuid.UUID) -> list[str]:
    """Return distinct active user IDs holding non-cancelled bookings for an event."""
    async with async_task_session() as db:
        stmt = (
            select(Booking.user_id)
            .join(User, Booking.user_id == User.id)
            .where(
                Booking.event_id == event_id,
                Booking.status.in_([BookingStatus.CONFIRMED, BookingStatus.PENDING]),
                Booking.deleted_at.is_(None),
                User.deleted_at.is_(None),
                User.is_active.is_(True),
            )
            .distinct()
        )
        user_ids = list((await db.execute(stmt)).scalars().all())
        return [str(uid) for uid in user_ids]


@celery_app.task(bind=True, name="app.tasks.notifications.deliver_notification")
def deliver_notification_task(
    self: Any,
    *,
    user_id: str,
    notification_type: str,
    title: str,
    body: str,
    data: dict[str, Any] | None = None,
) -> str | None:
    """Persist an in-app notification and dispatch an email via SMTP."""
    result = run_async(
        _create_notification_for_active_user(
            user_id=uuid.UUID(user_id),
            notification_type=NotificationType(notification_type),
            title=title,
            body=body,
            data=data or {},
        )
    )
    if result is None:
        return None

    notification_payload, recipient_email = result
    publish_user_notification_sync(
        user_id=uuid.UUID(user_id),
        payload=notification_payload,
    )
    send_email_notification(to_email=recipient_email, subject=title, body=body)
    return str(notification_payload["id"])


@celery_app.task(bind=True, name="app.tasks.notifications.notify_event_cancelled")
def notify_event_cancelled_task(
    self: Any,
    *,
    event_id: str,
    event_title: str,
) -> list[str]:
    """Fan out ``event_cancelled`` notifications to every user with an active booking."""
    user_ids = run_async(_find_active_booked_user_ids(uuid.UUID(event_id)))
    dispatched: list[str] = []
    for uid in user_ids:
        async_result = deliver_notification_task.delay(
            user_id=uid,
            notification_type=NotificationType.EVENT_CANCELLED.value,
            title=f"Event cancelled: {event_title}",
            body=f"The event '{event_title}' has been cancelled.",
            data={"event_id": event_id, "event_title": event_title},
        )
        if async_result.ready() and async_result.result is not None:
            dispatched.append(str(async_result.result))
        else:
            dispatched.append(str(async_result.id))
    return dispatched
