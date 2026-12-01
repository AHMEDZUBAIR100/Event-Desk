import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.models.booking import BookingStatus
from app.models.event import EventStatus
from app.schemas.events import CategoryRef


class BookingCreate(BaseModel):
    """Request payload for booking one or more tickets to an event."""

    quantity: int = Field(
        ...,
        ge=1,
        description="Number of tickets to reserve (minimum 1)",
    )


class BookingEventSummary(BaseModel):
    """Compact event representation embedded inside booking responses."""

    id: uuid.UUID
    title: str
    venue: str
    starts_at: datetime
    price: Decimal
    status: EventStatus
    tickets_available: int
    total_tickets: int
    category: CategoryRef | None = None

    model_config = ConfigDict(from_attributes=True)


class BookingRead(BaseModel):
    """Canonical booking response returned by booking endpoints."""

    id: uuid.UUID
    user_id: uuid.UUID
    event_id: uuid.UUID
    quantity: int
    total_price: Decimal
    status: BookingStatus
    event: BookingEventSummary
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class BookingListResponse(BaseModel):
    """Paginated list of bookings for the current user."""

    items: list[BookingRead]
    total: int
    page: int
    size: int
