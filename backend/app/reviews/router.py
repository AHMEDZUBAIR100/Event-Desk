import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import get_current_active_user, get_optional_current_user
from app.db.session import get_db
from app.models.event import Event
from app.models.review import Review
from app.models.user import User
from app.reviews import service
from app.reviews.dependencies import get_managed_review, get_replyable_review
from app.schemas.reviews import (
    ReviewCreate,
    ReviewListResponse,
    ReviewRead,
    ReviewReplyCreate,
    ReviewUpdate,
)

router = APIRouter(tags=["Reviews"])


@router.get(
    "/events/{event_id}/reviews",
    response_model=ReviewListResponse,
    status_code=status.HTTP_200_OK,
    summary="List reviews for an event",
)
async def list_event_reviews(
    event_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User | None, Depends(get_optional_current_user)] = None,
    page: Annotated[int, Query(ge=1, description="Page number (1-based)")] = 1,
    size: Annotated[int, Query(ge=1, le=100, description="Page size")] = 20,
) -> ReviewListResponse:
    """Return paginated top-level reviews with one-level replies and average rating."""
    return await service.list_event_reviews(
        db,
        event_id=event_id,
        page=page,
        size=size,
        current_user=current_user,
    )


@router.post(
    "/events/{event_id}/reviews",
    response_model=ReviewRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a review or reply for an event",
)
async def create_review(
    event_id: uuid.UUID,
    payload: ReviewCreate,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ReviewRead:
    """Create a top-level review (confirmed booking required) or organizer/admin reply."""
    return await service.create_review(
        db,
        event_id=event_id,
        current_user=current_user,
        payload=payload,
    )


@router.post(
    "/reviews/{review_id}/replies",
    response_model=ReviewRead,
    status_code=status.HTTP_201_CREATED,
    summary="Reply to a top-level review",
)
async def reply_to_review(
    payload: ReviewReplyCreate,
    target: Annotated[tuple[Review, Event], Depends(get_replyable_review)],
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ReviewRead:
    """Create a one-level organizer/admin reply to a top-level review."""
    parent_review, event = target
    return await service.create_reply(
        db,
        parent_review=parent_review,
        event=event,
        current_user=current_user,
        payload=payload,
    )


@router.patch(
    "/reviews/{review_id}",
    response_model=ReviewRead,
    status_code=status.HTTP_200_OK,
    summary="Edit a review or reply",
)
async def update_review(
    payload: ReviewUpdate,
    review: Annotated[Review, Depends(get_managed_review)],
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ReviewRead:
    """Update a review or reply owned by the caller (or any review for an admin)."""
    return await service.update_review(
        db,
        review=review,
        current_user=current_user,
        payload=payload,
    )


@router.delete(
    "/reviews/{review_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_model=None,
    summary="Soft-delete a review or reply",
)
async def delete_review(
    review: Annotated[Review, Depends(get_managed_review)],
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    """Soft-delete a review or reply owned by the caller (or any for an admin)."""
    await service.soft_delete_review(
        db,
        review=review,
        current_user=current_user,
    )
