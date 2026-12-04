"""Post-commit side-effect hooks for event lifecycle transitions (ADR 003)."""

import asyncio
import uuid

from app.realtime.pubsub import publish_event_availability
from app.tasks.notifications import notify_event_cancelled_task


async def on_event_cancelled(
    *,
    event_id: uuid.UUID,
    event_title: str,
    user_ids: list[str] | None = None,
) -> None:
    """Dispatch Celery cancellation notifications to all active ticket holders."""
    await asyncio.to_thread(
        notify_event_cancelled_task.delay,
        event_id=str(event_id),
        event_title=event_title,
        user_ids=user_ids,
    )


async def on_event_availability_changed(
    *,
    event_id: uuid.UUID,
    tickets_available: int,
) -> None:
    """Broadcast updated ticket availability when event capacity changes."""
    await publish_event_availability(
        event_id=event_id,
        tickets_available=tickets_available,
    )
