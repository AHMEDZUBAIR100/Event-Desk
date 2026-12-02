import uuid
from collections.abc import AsyncGenerator, Callable, Coroutine, Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import create_access_token, hash_password
from app.models.audit import AuditLog
from app.models.booking import Booking
from app.models.event import Event, EventStatus
from app.models.notification import Notification
from app.models.review import Review
from app.models.user import User, UserRole
from app.tasks.celery_app import celery_app


@pytest.fixture(autouse=True)
def celery_eager_mode(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Run Celery tasks synchronously in-process and disable SMTP by default."""
    prev_eager = celery_app.conf.task_always_eager
    prev_propagates = celery_app.conf.task_eager_propagates
    celery_app.conf.task_always_eager = True
    celery_app.conf.task_eager_propagates = True
    monkeypatch.setattr(settings, "SMTP_ENABLED", False)
    try:
        yield
    finally:
        celery_app.conf.task_always_eager = prev_eager
        celery_app.conf.task_eager_propagates = prev_propagates


@pytest.fixture
async def second_attendee(db_session: AsyncSession) -> AsyncGenerator[User, None]:
    """Second active attendee for notification isolation and fan-out tests."""
    suffix = uuid.uuid4().hex[:8]
    user = User(
        email=f"notif_attendee_{suffix}@example.com",
        hashed_password=hash_password("TestPassword123!"),
        full_name=f"Notif Attendee {suffix}",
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
        await db_session.execute(delete(Notification).where(Notification.user_id == user_id))
        await db_session.execute(
            delete(Review).where(Review.user_id == user_id, Review.parent_id.is_not(None))
        )
        await db_session.execute(delete(Review).where(Review.user_id == user_id))
        await db_session.execute(delete(AuditLog).where(AuditLog.actor_id == user_id))
        await db_session.execute(delete(Booking).where(Booking.user_id == user_id))
        await db_session.execute(delete(User).where(User.id == user_id))
        await db_session.commit()


@pytest.fixture
async def make_notif_event(
    db_session: AsyncSession,
    organizer_user: User,
) -> AsyncGenerator[Callable[..., Coroutine[Any, Any, Event]], None]:
    """Factory creating events for notification integration tests."""
    created_ids: list[uuid.UUID] = []

    async def _create(
        *,
        title: str | None = None,
        status: EventStatus = EventStatus.PUBLISHED,
        total_tickets: int = 20,
        starts_at: datetime | None = None,
    ) -> Event:
        event = Event(
            organizer_id=organizer_user.id,
            title=title or f"Notification Event {uuid.uuid4().hex[:6]}",
            description="Event for notification tests.",
            venue="Main Hall",
            starts_at=starts_at or (datetime.now(UTC) + timedelta(days=5)),
            price=Decimal("25.00"),
            total_tickets=total_tickets,
            tickets_available=total_tickets,
            status=status,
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
            booking_ids = list(
                (
                    await db_session.execute(
                        select(Booking.id).where(Booking.event_id.in_(created_ids))
                    )
                )
                .scalars()
                .all()
            )
            await db_session.execute(delete(Booking).where(Booking.event_id.in_(created_ids)))
            if booking_ids:
                await db_session.execute(
                    delete(AuditLog).where(
                        AuditLog.entity_type == "Booking",
                        AuditLog.entity_id.in_(booking_ids),
                    )
                )
            await db_session.execute(
                delete(AuditLog).where(
                    AuditLog.entity_type == "Event",
                    AuditLog.entity_id.in_(created_ids),
                )
            )
            await db_session.execute(delete(Event).where(Event.id.in_(created_ids)))
            await db_session.commit()
