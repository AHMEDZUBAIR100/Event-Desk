import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.models.user import UserRole


class AuditActorRef(BaseModel):
    """Minimal actor summary embedded inside audit log entries."""

    id: uuid.UUID
    email: str
    full_name: str
    role: UserRole

    model_config = ConfigDict(from_attributes=True)


class AuditLogRead(BaseModel):
    """Canonical audit log record returned by admin audit endpoints."""

    id: uuid.UUID
    actor_id: uuid.UUID | None = None
    actor: AuditActorRef | None = None
    action: str
    entity_type: str
    entity_id: uuid.UUID
    metadata: dict[str, Any] = Field(
        default_factory=dict,
        validation_alias="metadata_json",
    )
    created_at: datetime

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class AuditLogListResponse(BaseModel):
    """Paginated list of audit log entries."""

    items: list[AuditLogRead]
    total: int
    page: int
    size: int
