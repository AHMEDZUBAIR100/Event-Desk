import logging
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.auth.dependencies import ownership_check
from app.bookings import hooks
from app.models.audit import AuditLog
from app.models.booking import Booking, BookingStatus
from app.models.event import Event, EventStatus
from app.models.user import User, UserRole
from app.schemas.bookings import BookingCreate

logger = logging.getLogger(__name__)

_MAX_BOOKING_TOTAL_PRICE = Decimal("999999999999.99")

#: Relations needed by BookingRead. Uses selectinload so row-locking queries
#: never lock foreign tables.
_BOOKING_LOAD_OPTIONS = (selectinload(Booking.event).selectinload(Event.category),)


def _ensure_utc(value: datetime) -> datetime:
    """Return a timezone-aware UTC datetime."""
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _audit(
    db: AsyncSession,
    *,
    action: str,
    entity_id: uuid.UUID,
    actor_id: uuid.UUID,
    metadata: dict[str, Any],
) -> None:
    """Stage a Booking audit log row inside the caller's active transaction."""
    db.add(
        AuditLog(
            actor_id=actor_id,
            action=action,
            entity_type="Booking",
            entity_id=entity_id,
            metadata_json=metadata,
        )
    )


async def _load_booking_with_event(
    db: AsyncSession,
    booking_id: uuid.UUID,
    *,
    populate_existing: bool = False,
) -> Booking:
    """Load an active (non-deleted) booking with its event summary."""
    stmt: Select[tuple[Booking]] = (
        select(Booking)
        .join(Event, Booking.event_id == Event.id)
        .where(
            Booking.id == booking_id,
            Booking.deleted_at.is_(None),
            Event.deleted_at.is_(None),
        )
        .options(*_BOOKING_LOAD_OPTIONS)
    )
    if populate_existing:
        stmt = stmt.execution_options(populate_existing=True)
    booking = (await db.execute(stmt)).scalar_one_or_none()
    if booking is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Booking with id '{booking_id}' was not found.",
        )
    return booking


async def _dispatch_post_commit(coro_fn: Any, **kwargs: Any) -> None:
    """Invoke a post-commit hook without failing an already-committed booking."""
    try:
        await coro_fn(**kwargs)
    except Exception:
        logger.exception(
            "Post-commit booking hook %s failed", getattr(coro_fn, "__name__", coro_fn)
        )


async def create_booking(
    db: AsyncSession,
    *,
    event_id: uuid.UUID,
    current_user: User,
    payload: BookingCreate,
) -> Booking:
    """Reserve tickets for a published future event inside a single locked transaction.

    Uses ``SELECT ... FOR UPDATE`` on the target event row (ADR 001) so concurrent
    booking requests serialize on that event and can never oversell inventory.
    """
    lock_stmt = (
        select(Event)
        .where(
            Event.id == event_id,
            Event.deleted_at.is_(None),
        )
        .with_for_update()
    )
    event = (await db.execute(lock_stmt)).scalar_one_or_none()
    if event is None:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Event with id '{event_id}' was not found.",
        )

    if event.status != EventStatus.PUBLISHED:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only published events can be booked.",
        )

    now = datetime.now(UTC)
    if _ensure_utc(event.starts_at) <= now:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot book tickets for an event that has already started.",
        )

    if event.tickets_available == 0:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This event is sold out.",
        )

    if event.tickets_available < payload.quantity:
        remaining = event.tickets_available
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Not enough tickets available. Requested {payload.quantity}, "
                f"but only {remaining} remaining."
            ),
        )

    try:
        total_price = (event.price * payload.quantity).quantize(Decimal("0.01"))
        if total_price > _MAX_BOOKING_TOTAL_PRICE:
            await db.rollback()
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Booking total price exceeds the maximum supported amount.",
            )

        event.tickets_available -= payload.quantity
        event.updated_at = now

        booking = Booking(
            user_id=current_user.id,
            event_id=event.id,
            quantity=payload.quantity,
            total_price=total_price,
            status=BookingStatus.CONFIRMED,
        )
        db.add(booking)
        await db.flush()

        _audit(
            db,
            action="BOOKING_CREATE",
            entity_id=booking.id,
            actor_id=current_user.id,
            metadata={
                "event_id": str(event.id),
                "quantity": payload.quantity,
                "total_price": str(total_price),
                "tickets_available_after": event.tickets_available,
            },
        )
        tickets_available_after = event.tickets_available
        booking_id = booking.id

        await db.commit()
    except Exception:
        await db.rollback()
        raise

    loaded = await _load_booking_with_event(db, booking_id, populate_existing=True)

    # ADR 003: trigger notifications and live updates strictly after commit.
    await _dispatch_post_commit(
        hooks.on_booking_confirmed,
        booking_id=booking_id,
        user_id=current_user.id,
        event_id=event_id,
        quantity=payload.quantity,
        event_title=loaded.event.title,
    )
    await _dispatch_post_commit(
        hooks.on_event_availability_changed,
        event_id=event_id,
        tickets_available=tickets_available_after,
    )

    return loaded


async def list_my_bookings(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    page: int = 1,
    size: int = 20,
    booking_status: BookingStatus | None = None,
) -> tuple[list[Booking], int]:
    """Return a paginated list of the user's active (non-deleted) bookings."""
    conditions = [
        Booking.user_id == user_id,
        Booking.deleted_at.is_(None),
        Event.deleted_at.is_(None),
    ]
    if booking_status is not None:
        conditions.append(Booking.status == booking_status)

    count_stmt = (
        select(func.count(Booking.id))
        .select_from(Booking)
        .join(Event, Booking.event_id == Event.id)
        .where(*conditions)
    )
    total = int((await db.execute(count_stmt)).scalar_one())
    if total == 0:
        return [], 0

    offset = (page - 1) * size
    items_stmt = (
        select(Booking)
        .join(Event, Booking.event_id == Event.id)
        .where(*conditions)
        .options(*_BOOKING_LOAD_OPTIONS)
        .order_by(Booking.created_at.desc(), Booking.id.desc())
        .limit(size)
        .offset(offset)
    )
    items = list((await db.execute(items_stmt)).scalars().all())
    return items, total


async def list_event_bookings(
    db: AsyncSession,
    *,
    event_id: uuid.UUID,
    current_user: User,
    page: int = 1,
    size: int = 20,
    booking_status: BookingStatus | None = None,
) -> tuple[list[Booking], int]:
    """Return paginated bookings for an event (event organizer or admin only)."""
    event = (
        await db.execute(
            select(Event).where(
                Event.id == event_id,
                Event.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if event is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Event with id '{event_id}' was not found.",
        )

    ownership_check(event.organizer_id, current_user, allow_admin=True)

    conditions: list[Any] = [
        Booking.event_id == event_id,
        Booking.deleted_at.is_(None),
    ]
    if booking_status is not None:
        conditions.append(Booking.status == booking_status)

    total = int((await db.execute(select(func.count(Booking.id)).where(*conditions))).scalar_one())
    if total == 0:
        return [], 0

    offset = (page - 1) * size
    stmt = (
        select(Booking)
        .where(*conditions)
        .options(selectinload(Booking.user))
        .order_by(Booking.created_at.desc(), Booking.id.desc())
        .limit(size)
        .offset(offset)
    )
    items = list((await db.execute(stmt)).scalars().all())
    return items, total


async def get_booking(
    db: AsyncSession,
    *,
    booking_id: uuid.UUID,
    current_user: User,
) -> Booking:
    """Return a non-deleted booking if the caller is the owner or an admin."""
    booking = await _load_booking_with_event(db, booking_id)
    ownership_check(booking.user_id, current_user, allow_admin=True)
    return booking


async def cancel_booking(
    db: AsyncSession,
    *,
    booking_id: uuid.UUID,
    current_user: User,
) -> Booking:
    """Idempotently cancel a booking and return tickets to the event pool.

    Locks are acquired in strict global order (``Event`` first, then ``Booking``)
    to match ``create_booking`` and prevent deadlocks under concurrent traffic.
    """
    lookup_stmt = select(Booking.id, Booking.user_id, Booking.event_id).where(
        Booking.id == booking_id,
        Booking.deleted_at.is_(None),
    )
    row = (await db.execute(lookup_stmt)).one_or_none()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Booking with id '{booking_id}' was not found.",
        )

    ownership_check(row.user_id, current_user, allow_admin=True)
    event_id: uuid.UUID = row.event_id

    # Acquire locks in global order: Event -> Booking.
    event = (
        await db.execute(
            select(Event).where(Event.id == event_id, Event.deleted_at.is_(None)).with_for_update()
        )
    ).scalar_one_or_none()
    if event is None:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Event with id '{event_id}' was not found.",
        )

    booking = (
        await db.execute(
            select(Booking)
            .where(
                Booking.id == booking_id,
                Booking.deleted_at.is_(None),
            )
            .with_for_update()
        )
    ).scalar_one_or_none()
    if booking is None:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Booking with id '{booking_id}' was not found.",
        )

    # Idempotent no-op if already cancelled.
    if booking.status == BookingStatus.CANCELLED:
        await db.rollback()
        return await _load_booking_with_event(db, booking_id, populate_existing=True)

    now = datetime.now(UTC)
    if current_user.role != UserRole.ADMIN:
        if event.status != EventStatus.PUBLISHED:
            await db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Bookings for non-published events cannot be cancelled.",
            )
        if _ensure_utc(event.starts_at) <= now:
            await db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Bookings cannot be cancelled after the event has started.",
            )

    try:
        booking.status = BookingStatus.CANCELLED
        booking.updated_at = now
        event.tickets_available += booking.quantity
        event.updated_at = now

        _audit(
            db,
            action="BOOKING_CANCEL",
            entity_id=booking.id,
            actor_id=current_user.id,
            metadata={
                "event_id": str(event.id),
                "booking_owner_id": str(booking.user_id),
                "quantity_released": booking.quantity,
                "tickets_available_after": event.tickets_available,
            },
        )
        quantity_released = booking.quantity
        booking_owner_id = booking.user_id
        tickets_available_after = event.tickets_available

        await db.commit()
    except Exception:
        await db.rollback()
        raise

    loaded = await _load_booking_with_event(db, booking_id, populate_existing=True)

    # ADR 003: trigger post-commit hooks strictly after commit.
    await _dispatch_post_commit(
        hooks.on_booking_cancelled,
        booking_id=booking_id,
        user_id=booking_owner_id,
        event_id=event_id,
        quantity=quantity_released,
        event_title=loaded.event.title,
    )
    await _dispatch_post_commit(
        hooks.on_event_availability_changed,
        event_id=event_id,
        tickets_available=tickets_available_after,
    )

    return loaded
