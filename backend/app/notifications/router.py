import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import get_current_active_user
from app.db.session import get_db
from app.models.notification import Notification, NotificationType
from app.models.user import User
from app.notifications import service
from app.schemas.notifications import (
    MarkAllReadResponse,
    NotificationListResponse,
    NotificationRead,
    UnreadCountResponse,
)

router = APIRouter(prefix="/notifications", tags=["Notifications"])


@router.get(
    "",
    response_model=NotificationListResponse,
    status_code=status.HTTP_200_OK,
    summary="List current user's notifications",
)
async def list_notifications(
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    page: Annotated[int, Query(ge=1, description="Page number (1-based)")] = 1,
    size: Annotated[int, Query(ge=1, le=100, description="Page size")] = 20,
    notification_type: Annotated[
        NotificationType | None,
        Query(alias="type", description="Optional notification type filter"),
    ] = None,
    is_read: Annotated[
        bool | None,
        Query(description="Optional read-state filter"),
    ] = None,
) -> NotificationListResponse:
    """Return paginated notifications for the authenticated user."""
    items, total = await service.list_notifications(
        db,
        user_id=current_user.id,
        page=page,
        size=size,
        notification_type=notification_type,
        is_read=is_read,
    )
    return NotificationListResponse(
        items=[NotificationRead.model_validate(item) for item in items],
        total=total,
        page=page,
        size=size,
    )


@router.get(
    "/unread-count",
    response_model=UnreadCountResponse,
    status_code=status.HTTP_200_OK,
    summary="Get unread notification count",
)
async def get_unread_count(
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> UnreadCountResponse:
    """Return the count of unread notifications for the authenticated user."""
    unread_count = await service.get_unread_count(db, user_id=current_user.id)
    return UnreadCountResponse(unread_count=unread_count)


@router.patch(
    "/read-all",
    response_model=MarkAllReadResponse,
    status_code=status.HTTP_200_OK,
    summary="Mark all notifications as read",
)
async def mark_all_notifications_read(
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> MarkAllReadResponse:
    """Mark every unread notification for the authenticated user as read."""
    updated_count = await service.mark_all_read(db, user_id=current_user.id)
    return MarkAllReadResponse(updated_count=updated_count)


@router.patch(
    "/{notification_id}/read",
    response_model=NotificationRead,
    status_code=status.HTTP_200_OK,
    summary="Mark a notification as read",
)
async def mark_notification_read(
    notification_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Notification:
    """Mark a specific notification belonging to the caller as read."""
    return await service.set_notification_read_state(
        db,
        notification_id=notification_id,
        current_user=current_user,
        is_read=True,
    )


@router.patch(
    "/{notification_id}/unread",
    response_model=NotificationRead,
    status_code=status.HTTP_200_OK,
    summary="Mark a notification as unread",
)
async def mark_notification_unread(
    notification_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Notification:
    """Mark a specific notification belonging to the caller as unread."""
    return await service.set_notification_read_state(
        db,
        notification_id=notification_id,
        current_user=current_user,
        is_read=False,
    )
