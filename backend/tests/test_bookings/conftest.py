import uuid
from collections.abc import AsyncGenerator, Callable, Coroutine
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import create_access_token, hash_password
from app.models.audit import AuditLog
from app.models.booking import Booking
from app.models.event import Event, EventStatus
from app.models.user import User, UserRole


@pytest.fixture
async def other_attendee_user(db_session: AsyncSession) -> AsyncGenerator[User, None]:
    """Second attendee for IDOR and multi-user booking tests."""
    suffix = uuid.uuid4().hex[:8]
    user = User(
        email=f"other_attendee_{suffix}@example.com",
        hashed_password=hash_password("TestPassword123!"),
        full_name=f"Other Attendee {suffix}",
        role=UserRole.ATTENDEE,
        is_active=True,
    )
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)

    token = create_access_token(user.id)
    user.token = token  # type: ignore[attr-defined]
    user.headers = {"Authorization": f"Bearer {token}"}  # type: ignore[attr-defined]
    user_id = user.id

    try:
        yield user
    finally:
        await db_session.execute(delete(AuditLog).where(AuditLog.actor_id == user_id))
        await db_session.execute(delete(Booking).where(Booking.user_id == user_id))
        await db_session.execute(delete(User).where(User.id == user_id))
        await db_session.commit()


@pytest.fixture
async def make_event(
    db_session: AsyncSession,
    organizer_user: User,
) -> AsyncGenerator[Callable[..., Coroutine[Any, Any, Event]], None]:
    """Factory creating persisted events with automatic booking/audit cleanup."""
    created_ids: list[uuid.UUID] = []
    organizer_id = organizer_user.id

    async def _create(
        *,
        title: str | None = None,
        status: EventStatus = EventStatus.PUBLISHED,
        total_tickets: int = 20,
        tickets_available: int | None = None,
        price: Decimal = Decimal("49.50"),
        starts_at: datetime | None = None,
        deleted_at: datetime | None = None,
    ) -> Event:
        event = Event(
            organizer_id=organizer_id,
            title=title or f"Booking Test Event {uuid.uuid4().hex[:6]}",
            description="Event created for booking test suite.",
            venue="Main Hall",
            starts_at=starts_at or (datetime.now(UTC) + timedelta(days=14)),
            price=price,
            total_tickets=total_tickets,
            tickets_available=(total_tickets if tickets_available is None else tickets_available),
            status=status,
            deleted_at=deleted_at,
        )
        db_session.add(event)
        await db_session.commit()
        await db_session.refresh(event)
        created_ids.append(event.id)
        return event

    try:
        yield _create
    finally:
        if created_ids:
            booking_ids_result = await db_session.execute(
                delete(Booking).where(Booking.event_id.in_(created_ids)).returning(Booking.id)
            )
            booking_ids = list(booking_ids_result.scalars().all())
            if booking_ids:
                await db_session.execute(
                    delete(AuditLog).where(
                        AuditLog.entity_type == "Booking",
                        AuditLog.entity_id.in_(booking_ids),
                    )
                )
            await db_session.execute(delete(Event).where(Event.id.in_(created_ids)))
            await db_session.commit()
