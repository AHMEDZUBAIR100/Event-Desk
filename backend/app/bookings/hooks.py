"""Post-commit side-effect hooks for booking lifecycle events (ADR 003).

These stubs are invoked strictly *after* the database transaction commits.
Day 4 will replace the no-op bodies with Celery notification dispatches and
Redis pub/sub WebSocket broadcasts without changing transaction boundaries.
"""

import logging
import uuid

logger = logging.getLogger(__name__)


async def on_booking_confirmed(
    *,
    booking_id: uuid.UUID,
    user_id: uuid.UUID,
    event_id: uuid.UUID,
    quantity: int,
) -> None:
    """Stub hook called after a booking commits successfully."""
    logger.debug(
        "Post-commit hook on_booking_confirmed booking_id=%s user_id=%s event_id=%s qty=%d",
        booking_id,
        user_id,
        event_id,
        quantity,
    )


async def on_booking_cancelled(
    *,
    booking_id: uuid.UUID,
    user_id: uuid.UUID,
    event_id: uuid.UUID,
    quantity: int,
) -> None:
    """Stub hook called after a booking cancellation commits successfully."""
    logger.debug(
        "Post-commit hook on_booking_cancelled booking_id=%s user_id=%s event_id=%s qty=%d",
        booking_id,
        user_id,
        event_id,
        quantity,
    )


async def on_event_availability_changed(
    *,
    event_id: uuid.UUID,
    tickets_available: int,
) -> None:
    """Stub hook called after ticket inventory changes commit successfully."""
    logger.debug(
        "Post-commit hook on_event_availability_changed event_id=%s tickets_available=%d",
        event_id,
        tickets_available,
    )
