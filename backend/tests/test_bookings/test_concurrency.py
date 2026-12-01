import asyncio
import uuid
from typing import Any

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.bookings import hooks, service
from app.core.config import settings
from app.models.audit import AuditLog
from app.models.booking import Booking, BookingStatus
from app.models.user import User
from app.schemas.bookings import BookingCreate


@pytest.mark.asyncio
async def test_50_concurrent_bookings_never_oversell(
    db_session: AsyncSession,
    attendee_user: User,
    make_event: Any,
) -> None:
    """Day 3 proof test: 50 simultaneous booking requests for 10 tickets.

    Each request runs in its own independent PostgreSQL session behind an
    asyncio.Barrier so all 50 hit the row lock concurrently.
    """
    event = await make_event(title="Concurrency Proof Concert", total_tickets=10)
    event_id = event.id

    engine = create_async_engine(settings.ASYNC_DATABASE_URL, poolclass=NullPool)
    session_factory = async_sessionmaker(
        bind=engine,
        expire_on_commit=False,
        autoflush=False,
    )
    barrier = asyncio.Barrier(50)

    async def attempt_booking() -> tuple[str, int | None]:
        async with session_factory() as session:
            await barrier.wait()
            try:
                booking = await service.create_booking(
                    session,
                    event_id=event_id,
                    current_user=attendee_user,
                    payload=BookingCreate(quantity=1),
                )
                return ("success", booking.quantity)
            except HTTPException as exc:
                return ("conflict", exc.status_code)

    try:
        results = await asyncio.gather(*(attempt_booking() for _ in range(50)))
    finally:
        await engine.dispose()

    successes = [r for r in results if r[0] == "success"]
    conflicts = [r for r in results if r[0] == "conflict"]

    assert len(successes) == 10
    assert len(conflicts) == 40
    assert all(code == 409 for _, code in conflicts)

    await db_session.refresh(event)
    assert event.tickets_available == 0

    confirmed_sum = (
        await db_session.execute(
            select(func.coalesce(func.sum(Booking.quantity), 0)).where(
                Booking.event_id == event_id,
                Booking.status == BookingStatus.CONFIRMED,
                Booking.deleted_at.is_(None),
            )
        )
    ).scalar_one()
    assert int(confirmed_sum) == 10

    booking_ids = (
        (
            await db_session.execute(
                select(Booking.id).where(
                    Booking.event_id == event_id,
                    Booking.status == BookingStatus.CONFIRMED,
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(booking_ids) == 10

    audit_count = (
        await db_session.execute(
            select(func.count(AuditLog.id)).where(
                AuditLog.entity_type == "Booking",
                AuditLog.entity_id.in_(booking_ids),
                AuditLog.action == "BOOKING_CREATE",
            )
        )
    ).scalar_one()
    assert int(audit_count) == 10


@pytest.mark.asyncio
async def test_concurrent_book_and_cancel_keeps_inventory_consistent(
    db_session: AsyncSession,
    attendee_user: User,
    make_event: Any,
) -> None:
    """Simultaneous bookings and cancellations never deadlock or drift ticket inventory."""
    event = await make_event(title="Book + Cancel Race", total_tickets=10)
    event_id = event.id

    # Pre-book 5 tickets (leaving 5 available).
    pre_booked_ids: list[uuid.UUID] = []
    for _ in range(5):
        booking = await service.create_booking(
            db_session,
            event_id=event_id,
            current_user=attendee_user,
            payload=BookingCreate(quantity=1),
        )
        pre_booked_ids.append(booking.id)

    engine = create_async_engine(settings.ASYNC_DATABASE_URL, poolclass=NullPool)
    session_factory = async_sessionmaker(
        bind=engine,
        expire_on_commit=False,
        autoflush=False,
    )
    # 5 cancellations + 15 new bookings racing simultaneously.
    barrier = asyncio.Barrier(20)

    async def attempt_cancel(booking_id: uuid.UUID) -> str:
        async with session_factory() as session:
            await barrier.wait()
            cancelled = await service.cancel_booking(
                session,
                booking_id=booking_id,
                current_user=attendee_user,
            )
            assert cancelled.status == BookingStatus.CANCELLED
            return "cancelled"

    async def attempt_book() -> str:
        async with session_factory() as session:
            await barrier.wait()
            try:
                await service.create_booking(
                    session,
                    event_id=event_id,
                    current_user=attendee_user,
                    payload=BookingCreate(quantity=1),
                )
                return "booked"
            except HTTPException as exc:
                assert exc.status_code == 409
                return "rejected"

    try:
        tasks = [attempt_cancel(bid) for bid in pre_booked_ids] + [
            attempt_book() for _ in range(15)
        ]
        results = await asyncio.gather(*tasks)
    finally:
        await engine.dispose()

    assert results.count("cancelled") == 5
    booked_count = results.count("booked")
    rejected_count = results.count("rejected")
    assert booked_count + rejected_count == 15
    # At least the 5 initially available tickets must succeed, and never more than total 10.
    assert 5 <= booked_count <= 10

    await db_session.refresh(event)
    confirmed_sum = int(
        (
            await db_session.execute(
                select(func.coalesce(func.sum(Booking.quantity), 0)).where(
                    Booking.event_id == event_id,
                    Booking.status == BookingStatus.CONFIRMED,
                    Booking.deleted_at.is_(None),
                )
            )
        ).scalar_one()
    )
    assert 0 <= event.tickets_available <= event.total_tickets
    assert confirmed_sum == booked_count
    assert event.tickets_available == event.total_tickets - confirmed_sum


@pytest.mark.asyncio
async def test_concurrent_double_cancel_restores_tickets_once(
    db_session: AsyncSession,
    attendee_user: User,
    make_event: Any,
) -> None:
    """10 concurrent cancel calls for the same booking restore tickets exactly once."""
    event = await make_event(title="Double Cancel Race", total_tickets=10)
    booking = await service.create_booking(
        db_session,
        event_id=event.id,
        current_user=attendee_user,
        payload=BookingCreate(quantity=3),
    )
    booking_id = booking.id

    engine = create_async_engine(settings.ASYNC_DATABASE_URL, poolclass=NullPool)
    session_factory = async_sessionmaker(
        bind=engine,
        expire_on_commit=False,
        autoflush=False,
    )
    barrier = asyncio.Barrier(10)

    async def attempt_cancel() -> BookingStatus:
        async with session_factory() as session:
            await barrier.wait()
            result = await service.cancel_booking(
                session,
                booking_id=booking_id,
                current_user=attendee_user,
            )
            return result.status

    try:
        statuses = await asyncio.gather(*(attempt_cancel() for _ in range(10)))
    finally:
        await engine.dispose()

    assert all(st == BookingStatus.CANCELLED for st in statuses)

    await db_session.refresh(event)
    assert event.tickets_available == 10

    cancel_audit_count = int(
        (
            await db_session.execute(
                select(func.count(AuditLog.id)).where(
                    AuditLog.entity_type == "Booking",
                    AuditLog.entity_id == booking_id,
                    AuditLog.action == "BOOKING_CANCEL",
                )
            )
        ).scalar_one()
    )
    assert cancel_audit_count == 1


@pytest.mark.asyncio
async def test_booking_rollback_on_mid_transaction_failure(
    db_session: AsyncSession,
    attendee_user: User,
    make_event: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A mid-transaction failure rolls back inventory, booking, audit, and skips hooks."""
    event = await make_event(title="Rollback Proof Event", total_tickets=10)
    event_id = event.id
    hook_invoked = False

    def exploding_audit(*_args: Any, **_kwargs: Any) -> None:
        raise RuntimeError("Simulated database failure before commit")

    async def spy_hook(**_kwargs: Any) -> None:
        nonlocal hook_invoked
        hook_invoked = True

    monkeypatch.setattr(service, "_audit", exploding_audit)
    monkeypatch.setattr(hooks, "on_booking_confirmed", spy_hook)
    monkeypatch.setattr(hooks, "on_event_availability_changed", spy_hook)

    with pytest.raises(RuntimeError, match="Simulated database failure"):
        await service.create_booking(
            db_session,
            event_id=event_id,
            current_user=attendee_user,
            payload=BookingCreate(quantity=4),
        )

    await db_session.refresh(event)
    assert event.tickets_available == 10

    booking_count = int(
        (
            await db_session.execute(
                select(func.count(Booking.id)).where(Booking.event_id == event_id)
            )
        ).scalar_one()
    )
    assert booking_count == 0
    assert hook_invoked is False
