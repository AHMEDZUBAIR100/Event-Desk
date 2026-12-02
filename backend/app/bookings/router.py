import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import get_current_active_user, require_role
from app.bookings import service
from app.db.session import get_db
from app.models.booking import Booking, BookingStatus
from app.models.user import User, UserRole
from app.schemas.bookings import (
    BookingCreate,
    BookingListResponse,
    BookingRead,
    EventBookingListResponse,
    EventBookingRead,
)

router = APIRouter(tags=["Bookings"])

require_managed_roles = require_role(UserRole.ADMIN, UserRole.ORGANIZER)


@router.post(
    "/events/{event_id}/bookings",
    response_model=BookingRead,
    status_code=status.HTTP_201_CREATED,
    summary="Book tickets for an event",
)
async def create_booking(
    event_id: uuid.UUID,
    payload: BookingCreate,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Booking:
    """Reserve tickets for a published future event with row-level locking."""
    return await service.create_booking(
        db,
        event_id=event_id,
        current_user=current_user,
        payload=payload,
    )


@router.get(
    "/events/{event_id}/bookings",
    response_model=EventBookingListResponse,
    status_code=status.HTTP_200_OK,
    summary="List bookings for a managed event (organizer / admin)",
)
async def list_event_bookings(
    event_id: uuid.UUID,
    current_user: Annotated[User, Depends(require_managed_roles)],
    db: Annotated[AsyncSession, Depends(get_db)],
    page: Annotated[int, Query(ge=1, description="Page number (1-based)")] = 1,
    size: Annotated[int, Query(ge=1, le=100, description="Page size")] = 20,
    booking_status: Annotated[
        BookingStatus | None,
        Query(alias="status", description="Optional status filter"),
    ] = None,
) -> EventBookingListResponse:
    """Return paginated bookings for an event (event organizer or admin only)."""
    items, total = await service.list_event_bookings(
        db,
        event_id=event_id,
        current_user=current_user,
        page=page,
        size=size,
        booking_status=booking_status,
    )
    return EventBookingListResponse(
        items=[EventBookingRead.model_validate(item) for item in items],
        total=total,
        page=page,
        size=size,
    )


@router.get(
    "/bookings/me",
    response_model=BookingListResponse,
    status_code=status.HTTP_200_OK,
    summary="List current user's bookings",
)
async def list_my_bookings(
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    page: Annotated[int, Query(ge=1, description="Page number (1-based)")] = 1,
    size: Annotated[int, Query(ge=1, le=100, description="Page size")] = 20,
    booking_status: Annotated[
        BookingStatus | None,
        Query(alias="status", description="Optional status filter"),
    ] = None,
) -> BookingListResponse:
    """Return a paginated list of the authenticated user's bookings."""
    items, total = await service.list_my_bookings(
        db,
        user_id=current_user.id,
        page=page,
        size=size,
        booking_status=booking_status,
    )
    return BookingListResponse(
        items=[BookingRead.model_validate(item) for item in items],
        total=total,
        page=page,
        size=size,
    )


@router.get(
    "/bookings/{booking_id}",
    response_model=BookingRead,
    status_code=status.HTTP_200_OK,
    summary="Get booking details",
)
async def get_booking(
    booking_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Booking:
    """Return a booking owned by the caller, or any booking for an admin."""
    return await service.get_booking(
        db,
        booking_id=booking_id,
        current_user=current_user,
    )


@router.delete(
    "/bookings/{booking_id}",
    response_model=BookingRead,
    status_code=status.HTTP_200_OK,
    summary="Cancel a booking",
)
async def cancel_booking(
    booking_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Booking:
    """Idempotently cancel a booking and return tickets to the event pool."""
    return await service.cancel_booking(
        db,
        booking_id=booking_id,
        current_user=current_user,
    )
