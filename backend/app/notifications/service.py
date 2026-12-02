import uuid
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import ownership_check
from app.models.notification import Notification, NotificationType
from app.models.user import User


async def create_notification(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    notification_type: NotificationType | str,
    title: str,
    body: str,
    data: dict[str, Any] | None = None,
    commit: bool = True,
) -> Notification:
    """Create and persist a notification record for a user."""
    normalized_type = (
        notification_type
        if isinstance(notification_type, NotificationType)
        else NotificationType(notification_type)
    )
    notification = Notification(
        user_id=user_id,
        type=normalized_type,
        title=title,
        body=body,
        is_read=False,
        data=data or {},
    )
    db.add(notification)
    await db.flush()
    if commit:
        await db.commit()
        await db.refresh(notification)
    return notification


async def list_notifications(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    page: int = 1,
    size: int = 20,
    notification_type: NotificationType | None = None,
    is_read: bool | None = None,
) -> tuple[list[Notification], int]:
    """Return a paginated list of notifications for a user, ordered newest first."""
    conditions: list[Any] = [Notification.user_id == user_id]
    if notification_type is not None:
        conditions.append(Notification.type == notification_type)
    if is_read is not None:
        conditions.append(Notification.is_read.is_(is_read))

    total = int(
        (await db.execute(select(func.count(Notification.id)).where(*conditions))).scalar_one()
    )
    if total == 0:
        return [], 0

    offset = (page - 1) * size
    stmt = (
        select(Notification)
        .where(*conditions)
        .order_by(Notification.created_at.desc(), Notification.id.desc())
        .limit(size)
        .offset(offset)
    )
    items = list((await db.execute(stmt)).scalars().all())
    return items, total


async def get_unread_count(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
) -> int:
    """Return the count of unread notifications for a user."""
    stmt = select(func.count(Notification.id)).where(
        Notification.user_id == user_id,
        Notification.is_read.is_(False),
    )
    return int((await db.execute(stmt)).scalar_one())


async def set_notification_read_state(
    db: AsyncSession,
    *,
    notification_id: uuid.UUID,
    current_user: User,
    is_read: bool,
) -> Notification:
    """Mark a notification owned by ``current_user`` as read or unread."""
    notification = (
        await db.execute(select(Notification).where(Notification.id == notification_id))
    ).scalar_one_or_none()
    if notification is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Notification with id '{notification_id}' was not found.",
        )

    ownership_check(notification.user_id, current_user, allow_admin=False)

    if notification.is_read != is_read:
        notification.is_read = is_read
        await db.commit()
        await db.refresh(notification)
    return notification


async def mark_all_read(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
) -> int:
    """Mark all unread notifications for ``user_id`` as read and return the updated count."""
    stmt = (
        update(Notification)
        .where(
            Notification.user_id == user_id,
            Notification.is_read.is_(False),
        )
        .values(is_read=True)
    )
    result = await db.execute(stmt)
    await db.commit()
    return int(result.rowcount or 0)  # type: ignore[attr-defined]
