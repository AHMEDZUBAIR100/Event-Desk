import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.audit import AuditLog


def _ensure_utc(value: datetime) -> datetime:
    """Return a timezone-aware UTC datetime, assuming UTC for naive inputs."""
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


async def list_audit_logs(
    db: AsyncSession,
    *,
    page: int = 1,
    size: int = 20,
    actor_id: uuid.UUID | None = None,
    action: str | None = None,
    entity_type: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
) -> tuple[list[AuditLog], int]:
    """Return paginated audit log entries matching optional actor/action/date filters."""
    normalized_from = _ensure_utc(date_from) if date_from is not None else None
    normalized_to = _ensure_utc(date_to) if date_to is not None else None

    if (
        normalized_from is not None
        and normalized_to is not None
        and normalized_from > normalized_to
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="'date_from' must be earlier than or equal to 'date_to'.",
        )

    conditions: list[Any] = []
    if actor_id is not None:
        conditions.append(AuditLog.actor_id == actor_id)
    if action is not None and action.strip():
        conditions.append(func.lower(AuditLog.action) == action.strip().lower())
    if entity_type is not None and entity_type.strip():
        conditions.append(func.lower(AuditLog.entity_type) == entity_type.strip().lower())
    if normalized_from is not None:
        conditions.append(AuditLog.created_at >= normalized_from)
    if normalized_to is not None:
        conditions.append(AuditLog.created_at <= normalized_to)

    total = int((await db.execute(select(func.count(AuditLog.id)).where(*conditions))).scalar_one())
    if total == 0:
        return [], 0

    offset = (page - 1) * size
    stmt = (
        select(AuditLog)
        .where(*conditions)
        .options(selectinload(AuditLog.actor))
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .limit(size)
        .offset(offset)
    )
    items = list((await db.execute(stmt)).scalars().all())
    return items, total
