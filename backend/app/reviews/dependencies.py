import uuid
from typing import Annotated

from fastapi import Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.auth.dependencies import get_current_active_user, ownership_check
from app.db.session import get_db
from app.models.event import Event
from app.models.review import Review
from app.models.user import User


async def get_managed_review(
    review_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Review:
    """Load an active review and enforce author-own / admin-any permission."""
    stmt = (
        select(Review)
        .where(
            Review.id == review_id,
            Review.deleted_at.is_(None),
        )
        .options(
            selectinload(Review.user),
            selectinload(Review.event),
        )
    )
    review = (await db.execute(stmt)).scalar_one_or_none()
    if review is None or review.event is None or review.event.deleted_at is not None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Review with id '{review_id}' was not found.",
        )

    ownership_check(review.user_id, current_user, allow_admin=True)
    return review


async def get_replyable_review(
    review_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> tuple[Review, Event]:
    """Load a top-level review and enforce organizer-own / admin-any reply permission."""
    review_stmt = select(Review).where(
        Review.id == review_id,
        Review.deleted_at.is_(None),
    )
    review = (await db.execute(review_stmt)).scalar_one_or_none()
    if review is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Review with id '{review_id}' was not found.",
        )

    event_stmt = select(Event).where(
        Event.id == review.event_id,
        Event.deleted_at.is_(None),
    )
    event = (await db.execute(event_stmt)).scalar_one_or_none()
    if event is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Event with id '{review.event_id}' was not found.",
        )

    ownership_check(event.organizer_id, current_user, allow_admin=True)

    if review.parent_id is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Replies are limited to one level; cannot reply to a reply.",
        )

    return review, event
