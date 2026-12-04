"""Post-commit side-effect hooks for booking lifecycle events (ADR 003).

These hooks are invoked strictly *after* the database transaction commits.
"""

import asyncio
import logging
import uuid

from app.models.notification import NotificationType
from app.realtime.pubsub import publish_event_availability
from app.tasks.notifications import deliver_notification_task

logger = logging.getLogger(__name__)


async def on_booking_confirmed(
    *,
    booking_id: uuid.UUID,
    user_id: uuid.UUID,
    event_id: uuid.UUID,
    quantity: int,
    event_title: str | None = None,
) -> None:
    """Dispatch a ``booking_confirmed`` Celery notification after commit."""
    label = f"'{event_title}'" if event_title else "your event"
    await asyncio.to_thread(
        deliver_notification_task.delay,
        user_id=str(user_id),
        notification_type=NotificationType.BOOKING_CONFIRMED.value,
        title=f"Booking confirmed{f': {event_title}' if event_title else ''}",
        body=f"Your booking for {quantity} ticket(s) to {label} is confirmed.",
        data={
            "booking_id": str(booking_id),
            "event_id": str(event_id),
            "quantity": quantity,
            "dedupe_key": f"booking_confirmed:{booking_id}",
        },
    )


async def on_booking_cancelled(
    *,
    booking_id: uuid.UUID,
    user_id: uuid.UUID,
    event_id: uuid.UUID,
    quantity: int,
    event_title: str | None = None,
) -> None:
    """Dispatch a ``booking_cancellation`` Celery notification after commit."""
    label = f"'{event_title}'" if event_title else "your event"
    await asyncio.to_thread(
        deliver_notification_task.delay,
        user_id=str(user_id),
        notification_type=NotificationType.BOOKING_CANCELLATION.value,
        title=f"Booking cancelled{f': {event_title}' if event_title else ''}",
        body=f"Your booking for {quantity} ticket(s) to {label} has been cancelled.",
        data={
            "booking_id": str(booking_id),
            "event_id": str(event_id),
            "quantity": quantity,
            "dedupe_key": f"booking_cancellation:{booking_id}",
        },
    )


async def on_event_availability_changed(
    *,
    event_id: uuid.UUID,
    tickets_available: int,
) -> None:
    """Broadcast updated ticket availability over Redis pub/sub after commit."""
    await publish_event_availability(
        event_id=event_id,
        tickets_available=tickets_available,
    )
