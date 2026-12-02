"""Re-export notification Pydantic schemas for module-local imports."""

from app.schemas.notifications import (
    MarkAllReadResponse,
    NotificationListResponse,
    NotificationRead,
    UnreadCountResponse,
)

__all__ = [
    "MarkAllReadResponse",
    "NotificationListResponse",
    "NotificationRead",
    "UnreadCountResponse",
]
