import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit import service
from app.auth.dependencies import require_role
from app.db.session import get_db
from app.models.user import User, UserRole
from app.schemas.audit import AuditLogListResponse, AuditLogRead

router = APIRouter(prefix="/audit-logs", tags=["Audit Logs"])

require_admin = require_role(UserRole.ADMIN)


@router.get(
    "",
    response_model=AuditLogListResponse,
    status_code=status.HTTP_200_OK,
    summary="List audit logs (admin only)",
)
async def list_audit_logs(
    _admin: Annotated[User, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    page: Annotated[int, Query(ge=1, description="Page number (1-based)")] = 1,
    size: Annotated[int, Query(ge=1, le=100, description="Page size")] = 20,
    actor_id: Annotated[uuid.UUID | None, Query(description="Filter by actor user ID")] = None,
    action: Annotated[str | None, Query(description="Filter by action name")] = None,
    entity_type: Annotated[
        str | None,
        Query(description="Filter by entity type (e.g. Event, Booking, User, Review)"),
    ] = None,
    date_from: Annotated[
        datetime | None,
        Query(description="Include logs at or after this ISO 8601 timestamp"),
    ] = None,
    date_to: Annotated[
        datetime | None,
        Query(description="Include logs at or before this ISO 8601 timestamp"),
    ] = None,
) -> AuditLogListResponse:
    """Return paginated audit log entries filtered by actor, action, entity type, or date."""
    items, total = await service.list_audit_logs(
        db,
        page=page,
        size=size,
        actor_id=actor_id,
        action=action,
        entity_type=entity_type,
        date_from=date_from,
        date_to=date_to,
    )
    return AuditLogListResponse(
        items=[AuditLogRead.model_validate(item) for item in items],
        total=total,
        page=page,
        size=size,
    )
