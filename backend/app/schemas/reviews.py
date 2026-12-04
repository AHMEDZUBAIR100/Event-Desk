import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.user import UserRole


class ReviewAuthorRef(BaseModel):
    """Public author summary embedded inside review and reply responses."""

    id: uuid.UUID
    full_name: str
    role: UserRole

    model_config = ConfigDict(from_attributes=True)


class ReviewCreate(BaseModel):
    """Payload for submitting an event review or a one-level reply."""

    rating: int | None = Field(
        default=None,
        ge=1,
        le=5,
        description="Star rating between 1 and 5 (required for top-level reviews; forbidden on replies).",
    )
    comment: str = Field(..., min_length=1, max_length=5000)
    parent_id: uuid.UUID | None = Field(
        default=None,
        description="Optional parent review ID for a one-level organizer/admin reply.",
    )

    @field_validator("comment")
    @classmethod
    def _strip_non_blank_comment(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Comment must not be blank.")
        return cleaned

    @model_validator(mode="after")
    def _validate_rating_vs_parent(self) -> "ReviewCreate":
        if self.parent_id is None and self.rating is None:
            raise ValueError("Rating (1-5) is required for top-level reviews.")
        if self.parent_id is not None and self.rating is not None:
            raise ValueError("Replies cannot include a rating.")
        return self


class ReviewReplyCreate(BaseModel):
    """Payload for replying to a top-level review."""

    comment: str = Field(..., min_length=1, max_length=5000)

    @field_validator("comment")
    @classmethod
    def _strip_non_blank_comment(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Comment must not be blank.")
        return cleaned


class ReviewUpdate(BaseModel):
    """Payload for partially updating a review or reply."""

    rating: int | None = Field(default=None, ge=1, le=5)
    comment: str | None = Field(default=None, min_length=1, max_length=5000)

    @field_validator("comment")
    @classmethod
    def _strip_non_blank_comment(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Comment must not be blank.")
        return cleaned

    @model_validator(mode="after")
    def _validate_patch_fields(self) -> "ReviewUpdate":
        if not self.model_fields_set:
            raise ValueError("At least one field ('rating' or 'comment') must be provided.")
        for field_name in ("rating", "comment"):
            if field_name in self.model_fields_set and getattr(self, field_name) is None:
                raise ValueError(f"Field '{field_name}' may not be null.")
        return self


class ReviewReplyRead(BaseModel):
    """Serialized one-level reply embedded under a top-level review."""

    id: uuid.UUID
    user_id: uuid.UUID
    event_id: uuid.UUID
    parent_id: uuid.UUID
    comment: str
    mentions: list[str] = Field(default_factory=list)
    author: ReviewAuthorRef
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ReviewRead(BaseModel):
    """Canonical review (or reply) representation returned by review endpoints."""

    id: uuid.UUID
    user_id: uuid.UUID
    event_id: uuid.UUID
    parent_id: uuid.UUID | None = None
    rating: int | None = None
    comment: str
    mentions: list[str] = Field(default_factory=list)
    author: ReviewAuthorRef
    replies: list[ReviewReplyRead] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ReviewListResponse(BaseModel):
    """Paginated list of top-level reviews for an event."""

    items: list[ReviewRead]
    total: int
    page: int
    size: int
    average_rating: float | None = None
    viewer_can_review: bool = False
    viewer_has_reviewed: bool = False
