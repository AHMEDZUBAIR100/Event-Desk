import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict

from app.models.notification import NotificationType


class NotificationRead(BaseModel):
    """Canonical notification representation returned by notification endpoints."""

    id: uuid.UUID
    user_id: uuid.UUID
    type: NotificationType
    title: str
    body: str
    is_read: bool
    data: dict[str, Any]
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class NotificationListResponse(BaseModel):
    """Paginated list of notifications for the current user."""

    items: list[NotificationRead]
    total: int
    page: int
    size: int


class UnreadCountResponse(BaseModel):
    """Unread notification count for the current user."""

    unread_count: int


class MarkAllReadResponse(BaseModel):
    """Number of notifications marked as read."""

    updated_count: int
