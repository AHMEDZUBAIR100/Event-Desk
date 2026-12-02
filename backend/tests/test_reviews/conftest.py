import uuid
from collections.abc import AsyncGenerator, Callable, Coroutine
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import create_access_token, hash_password
from app.models.audit import AuditLog
from app.models.booking import Booking, BookingStatus
from app.models.event import Event, EventStatus
from app.models.review import Review
from app.models.user import User, UserRole


async def _cleanup_user_records(db: AsyncSession, user_id: uuid.UUID) -> None:
    """Delete dependent reviews, bookings, audit logs, events, then the user."""
    owned_event_ids = select(Event.id).where(Event.organizer_id == user_id)
    await db.execute(
        delete(Review).where(
            Review.parent_id.is_not(None),
            (Review.user_id == user_id) | (Review.event_id.in_(owned_event_ids)),
        )
    )
    await db.execute(
        delete(Review).where((Review.user_id == user_id) | (Review.event_id.in_(owned_event_ids)))
    )
    await db.execute(delete(AuditLog).where(AuditLog.actor_id == user_id))
    await db.execute(delete(Booking).where(Booking.user_id == user_id))
    await db.execute(delete(Booking).where(Booking.event_id.in_(owned_event_ids)))
    await db.execute(delete(Event).where(Event.organizer_id == user_id))
    await db.execute(delete(User).where(User.id == user_id))
    await db.commit()


@pytest.fixture
async def second_attendee_user(db_session: AsyncSession) -> AsyncGenerator[User, None]:
    """Second attendee for ownership/IDOR and multi-reviewer tests."""
    suffix = uuid.uuid4().hex[:8]
    user = User(
        email=f"second_attendee_{suffix}@example.com",
        hashed_password=hash_password("TestPassword123!"),
        full_name=f"Second Attendee {suffix}",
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
        await db_session.rollback()
        await _cleanup_user_records(db_session, user_id)


@pytest.fixture
async def second_organizer_user(db_session: AsyncSession) -> AsyncGenerator[User, None]:
    """Second organizer who does not own events created by ``organizer_user``."""
    suffix = uuid.uuid4().hex[:8]
    user = User(
        email=f"other_organizer_{suffix}@example.com",
        hashed_password=hash_password("TestPassword123!"),
        full_name=f"Other Organizer {suffix}",
        role=UserRole.ORGANIZER,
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
        await db_session.rollback()
        await _cleanup_user_records(db_session, user_id)


@pytest.fixture
async def make_review_event(
    db_session: AsyncSession,
    organizer_user: User,
) -> AsyncGenerator[Callable[..., Coroutine[Any, Any, Event]], None]:
    """Factory creating events for review tests with full cascade cleanup."""
    created_ids: list[uuid.UUID] = []
    default_organizer_id = organizer_user.id

    async def _create(
        *,
        organizer_id: uuid.UUID | None = None,
        title: str | None = None,
        status: EventStatus = EventStatus.PUBLISHED,
        total_tickets: int = 50,
        starts_at: datetime | None = None,
        deleted_at: datetime | None = None,
    ) -> Event:
        event = Event(
            organizer_id=organizer_id or default_organizer_id,
            title=title or f"Review Event {uuid.uuid4().hex[:6]}",
            description="Event created for review testing.",
            venue="Review Hall",
            starts_at=starts_at or (datetime.now(UTC) + timedelta(days=7)),
            price=Decimal("30.00"),
            total_tickets=total_tickets,
            tickets_available=total_tickets,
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
            await db_session.rollback()
            review_ids = list(
                (
                    await db_session.execute(
                        select(Review.id).where(Review.event_id.in_(created_ids))
                    )
                )
                .scalars()
                .all()
            )
            await db_session.execute(
                delete(Review).where(
                    Review.event_id.in_(created_ids),
                    Review.parent_id.is_not(None),
                )
            )
            await db_session.execute(delete(Review).where(Review.event_id.in_(created_ids)))
            if review_ids:
                await db_session.execute(
                    delete(AuditLog).where(
                        AuditLog.entity_type == "Review",
                        AuditLog.entity_id.in_(review_ids),
                    )
                )
            await db_session.execute(delete(Booking).where(Booking.event_id.in_(created_ids)))
            await db_session.execute(delete(Event).where(Event.id.in_(created_ids)))
            await db_session.commit()


@pytest.fixture
def make_booking(
    db_session: AsyncSession,
) -> Callable[..., Coroutine[Any, Any, Booking]]:
    """Factory creating a booking in a specific status/deleted state."""

    async def _create(
        *,
        user: User,
        event: Event,
        status: BookingStatus = BookingStatus.CONFIRMED,
        quantity: int = 1,
        deleted_at: datetime | None = None,
    ) -> Booking:
        booking = Booking(
            user_id=user.id,
            event_id=event.id,
            quantity=quantity,
            total_price=(event.price * quantity),
            status=status,
            deleted_at=deleted_at,
        )
        db_session.add(booking)
        await db_session.commit()
        await db_session.refresh(booking)
        return booking

    return _create
