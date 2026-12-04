import logging
import uuid
from collections import defaultdict
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.auth.dependencies import ownership_check
from app.models.audit import AuditLog
from app.models.booking import Booking, BookingStatus
from app.models.event import Event, EventStatus
from app.models.review import Review
from app.models.user import User
from app.reviews import hooks
from app.reviews.mentions import parse_mentions, resolve_mentioned_users
from app.schemas.reviews import (
    ReviewAuthorRef,
    ReviewCreate,
    ReviewListResponse,
    ReviewRead,
    ReviewReplyCreate,
    ReviewReplyRead,
    ReviewUpdate,
)

logger = logging.getLogger(__name__)


def _audit(
    db: AsyncSession,
    *,
    action: str,
    entity_id: uuid.UUID,
    actor_id: uuid.UUID,
    metadata: dict[str, Any],
) -> None:
    """Stage a Review audit log row inside the caller's active transaction."""
    db.add(
        AuditLog(
            actor_id=actor_id,
            action=action,
            entity_type="Review",
            entity_id=entity_id,
            metadata_json=metadata,
        )
    )


async def _dispatch_post_commit(coro_fn: Any, **kwargs: Any) -> None:
    """Invoke a post-commit hook without failing an already-committed review write."""
    try:
        await coro_fn(**kwargs)
    except Exception:
        logger.exception(
            "Post-commit review hook %s failed",
            getattr(coro_fn, "__name__", coro_fn),
        )


def serialize_reply(reply: Review) -> ReviewReplyRead:
    """Serialize a child reply ORM object into ``ReviewReplyRead``."""
    return ReviewReplyRead(
        id=reply.id,
        user_id=reply.user_id,
        event_id=reply.event_id,
        parent_id=reply.parent_id,  # type: ignore[arg-type]
        comment=reply.comment,
        mentions=parse_mentions(reply.comment),
        author=ReviewAuthorRef.model_validate(reply.user),
        created_at=reply.created_at,
        updated_at=reply.updated_at,
    )


def serialize_review(
    review: Review,
    active_replies: list[Review] | None = None,
) -> ReviewRead:
    """Serialize a top-level review or reply ORM object into ``ReviewRead``."""
    ordered_replies = sorted(
        active_replies or [],
        key=lambda item: (item.created_at, item.id),
    )
    return ReviewRead(
        id=review.id,
        user_id=review.user_id,
        event_id=review.event_id,
        parent_id=review.parent_id,
        rating=review.rating,
        comment=review.comment,
        mentions=parse_mentions(review.comment),
        author=ReviewAuthorRef.model_validate(review.user),
        replies=[serialize_reply(reply) for reply in ordered_replies],
        created_at=review.created_at,
        updated_at=review.updated_at,
    )


async def _load_review_with_author(
    db: AsyncSession,
    review_id: uuid.UUID,
    *,
    populate_existing: bool = False,
) -> Review:
    """Load an active review with its author eagerly loaded."""
    stmt = (
        select(Review)
        .where(Review.id == review_id, Review.deleted_at.is_(None))
        .options(selectinload(Review.user), selectinload(Review.event))
    )
    if populate_existing:
        stmt = stmt.execution_options(populate_existing=True)
    review = (await db.execute(stmt)).scalar_one()
    return review


async def _load_active_replies(
    db: AsyncSession,
    parent_ids: list[uuid.UUID],
) -> dict[uuid.UUID, list[Review]]:
    """Fetch active (non-deleted) replies grouped by parent review ID."""
    if not parent_ids:
        return {}
    stmt = (
        select(Review)
        .where(
            Review.parent_id.in_(parent_ids),
            Review.deleted_at.is_(None),
        )
        .options(selectinload(Review.user))
        .order_by(Review.created_at.asc(), Review.id.asc())
    )
    replies = list((await db.execute(stmt)).scalars().all())
    grouped: dict[uuid.UUID, list[Review]] = defaultdict(list)
    for reply in replies:
        if reply.parent_id is not None:
            grouped[reply.parent_id].append(reply)
    return grouped


async def list_event_reviews(
    db: AsyncSession,
    *,
    event_id: uuid.UUID,
    page: int = 1,
    size: int = 20,
    current_user: User | None = None,
) -> ReviewListResponse:
    """Return paginated top-level reviews for a non-draft, non-deleted event."""
    event = (
        await db.execute(
            select(Event).where(
                Event.id == event_id,
                Event.deleted_at.is_(None),
                Event.status != EventStatus.DRAFT,
            )
        )
    ).scalar_one_or_none()
    if event is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Event with id '{event_id}' was not found.",
        )

    viewer_has_reviewed = False
    viewer_can_review = False
    if current_user is not None:
        existing_review_id = (
            await db.execute(
                select(Review.id)
                .where(
                    Review.event_id == event_id,
                    Review.user_id == current_user.id,
                    Review.parent_id.is_(None),
                    Review.deleted_at.is_(None),
                )
                .limit(1)
            )
        ).scalar_one_or_none()
        viewer_has_reviewed = existing_review_id is not None
        if not viewer_has_reviewed:
            confirmed_booking_id = (
                await db.execute(
                    select(Booking.id)
                    .where(
                        Booking.event_id == event_id,
                        Booking.user_id == current_user.id,
                        Booking.status == BookingStatus.CONFIRMED,
                        Booking.deleted_at.is_(None),
                    )
                    .limit(1)
                )
            ).scalar_one_or_none()
            viewer_can_review = confirmed_booking_id is not None

    base_conditions = (
        Review.event_id == event_id,
        Review.parent_id.is_(None),
        Review.deleted_at.is_(None),
    )

    stats_row = (
        await db.execute(
            select(func.count(Review.id), func.avg(Review.rating)).where(*base_conditions)
        )
    ).one()
    total = int(stats_row[0] or 0)
    raw_avg = stats_row[1]
    average_rating = round(float(raw_avg), 2) if raw_avg is not None and total > 0 else None

    if total == 0:
        return ReviewListResponse(
            items=[],
            total=0,
            page=page,
            size=size,
            average_rating=None,
            viewer_can_review=viewer_can_review,
            viewer_has_reviewed=viewer_has_reviewed,
        )

    offset = (page - 1) * size
    reviews_stmt = (
        select(Review)
        .where(*base_conditions)
        .options(selectinload(Review.user))
        .order_by(Review.created_at.desc(), Review.id.desc())
        .limit(size)
        .offset(offset)
    )
    reviews = list((await db.execute(reviews_stmt)).scalars().all())
    replies_by_parent = await _load_active_replies(db, [r.id for r in reviews])

    return ReviewListResponse(
        items=[serialize_review(r, replies_by_parent.get(r.id, [])) for r in reviews],
        total=total,
        page=page,
        size=size,
        average_rating=average_rating,
        viewer_can_review=viewer_can_review,
        viewer_has_reviewed=viewer_has_reviewed,
    )


async def create_review(
    db: AsyncSession,
    *,
    event_id: uuid.UUID,
    current_user: User,
    payload: ReviewCreate,
) -> ReviewRead:
    """Create a top-level review (confirmed booking required) or one-level reply."""
    if payload.parent_id is not None:
        parent = (
            await db.execute(
                select(Review).where(
                    Review.id == payload.parent_id,
                    Review.event_id == event_id,
                    Review.deleted_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if parent is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Parent review with id '{payload.parent_id}' was not found for this event.",
            )

        event = (
            await db.execute(select(Event).where(Event.id == event_id, Event.deleted_at.is_(None)))
        ).scalar_one_or_none()
        if event is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Event with id '{event_id}' was not found.",
            )

        ownership_check(event.organizer_id, current_user, allow_admin=True)

        if parent.parent_id is not None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Replies are limited to one level; cannot reply to a reply.",
            )

        return await create_reply(
            db,
            parent_review=parent,
            event=event,
            current_user=current_user,
            payload=ReviewReplyCreate(comment=payload.comment),
        )

    # Top-level review path
    event = (
        await db.execute(
            select(Event).where(
                Event.id == event_id,
                Event.deleted_at.is_(None),
                Event.status != EventStatus.DRAFT,
            )
        )
    ).scalar_one_or_none()
    if event is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Event with id '{event_id}' was not found.",
        )

    confirmed_booking = (
        await db.execute(
            select(Booking.id)
            .where(
                Booking.event_id == event_id,
                Booking.user_id == current_user.id,
                Booking.status == BookingStatus.CONFIRMED,
                Booking.deleted_at.is_(None),
            )
            .limit(1)
        )
    ).scalar_one_or_none()
    if confirmed_booking is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only users with a confirmed booking for this event can submit a review.",
        )

    existing_review = (
        await db.execute(
            select(Review.id)
            .where(
                Review.event_id == event_id,
                Review.user_id == current_user.id,
                Review.parent_id.is_(None),
                Review.deleted_at.is_(None),
            )
            .limit(1)
        )
    ).scalar_one_or_none()
    if existing_review is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="You have already reviewed this event.",
        )

    review = Review(
        user_id=current_user.id,
        event_id=event_id,
        parent_id=None,
        rating=payload.rating,
        comment=payload.comment,
    )
    db.add(review)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="You have already reviewed this event.",
        ) from exc

    mentions = parse_mentions(review.comment)
    mentioned_users = await resolve_mentioned_users(
        db,
        mentions,
        exclude_user_id=current_user.id,
        event_id=event_id,
    )
    mentioned_user_ids = [user.id for user in mentioned_users]

    _audit(
        db,
        action="REVIEW_CREATE",
        entity_id=review.id,
        actor_id=current_user.id,
        metadata={
            "event_id": str(event_id),
            "rating": review.rating,
            "mentions": mentions,
        },
    )

    review_id = review.id
    rating_val = int(review.rating)  # type: ignore[arg-type]
    event_title = event.title
    organizer_id = event.organizer_id

    try:
        await db.commit()
    except Exception:
        await db.rollback()
        raise

    loaded = await _load_review_with_author(db, review_id, populate_existing=True)

    await _dispatch_post_commit(
        hooks.on_review_created,
        review_id=review_id,
        event_id=event_id,
        event_title=event_title,
        organizer_id=organizer_id,
        author_id=current_user.id,
        author_name=current_user.full_name,
        rating=rating_val,
        mentioned_user_ids=mentioned_user_ids,
    )

    return serialize_review(loaded, [])


async def create_reply(
    db: AsyncSession,
    *,
    parent_review: Review,
    event: Event,
    current_user: User,
    payload: ReviewReplyCreate,
) -> ReviewRead:
    """Create a one-level organizer/admin reply to a top-level review."""
    reply = Review(
        user_id=current_user.id,
        event_id=event.id,
        parent_id=parent_review.id,
        rating=None,
        comment=payload.comment,
    )
    db.add(reply)
    await db.flush()

    mentions = parse_mentions(reply.comment)
    mentioned_users = await resolve_mentioned_users(
        db,
        mentions,
        exclude_user_id=current_user.id,
        event_id=event.id,
    )
    mentioned_user_ids = [user.id for user in mentioned_users]

    _audit(
        db,
        action="REVIEW_REPLY_CREATE",
        entity_id=reply.id,
        actor_id=current_user.id,
        metadata={
            "event_id": str(event.id),
            "parent_id": str(parent_review.id),
            "mentions": mentions,
        },
    )

    reply_id = reply.id
    parent_review_id = parent_review.id
    parent_author_id = parent_review.user_id
    event_id = event.id
    event_title = event.title

    try:
        await db.commit()
    except Exception:
        await db.rollback()
        raise

    loaded = await _load_review_with_author(db, reply_id, populate_existing=True)

    await _dispatch_post_commit(
        hooks.on_review_reply_created,
        reply_id=reply_id,
        parent_review_id=parent_review_id,
        event_id=event_id,
        event_title=event_title,
        parent_author_id=parent_author_id,
        author_id=current_user.id,
        author_name=current_user.full_name,
        mentioned_user_ids=mentioned_user_ids,
    )

    return serialize_review(loaded, [])


async def update_review(
    db: AsyncSession,
    *,
    review: Review,
    current_user: User,
    payload: ReviewUpdate,
) -> ReviewRead:
    """Update a review (rating/comment) or reply (comment only)."""
    changed_fields = payload.model_fields_set
    if review.parent_id is not None and "rating" in changed_fields:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Replies cannot include a rating.",
        )

    old_mentions = parse_mentions(review.comment)
    old_mentioned_users = await resolve_mentioned_users(
        db,
        old_mentions,
        exclude_user_id=current_user.id,
        event_id=review.event_id,
    )
    old_mentioned_user_ids = {user.id for user in old_mentioned_users}

    if "rating" in changed_fields:
        review.rating = payload.rating
    if "comment" in changed_fields and payload.comment is not None:
        review.comment = payload.comment

    review.updated_at = datetime.now(UTC)

    new_mentions = parse_mentions(review.comment)
    new_mentioned_users = await resolve_mentioned_users(
        db,
        new_mentions,
        exclude_user_id=current_user.id,
        event_id=review.event_id,
    )
    newly_mentioned_user_ids = [
        user.id for user in new_mentioned_users if user.id not in old_mentioned_user_ids
    ]

    _audit(
        db,
        action="REVIEW_UPDATE",
        entity_id=review.id,
        actor_id=current_user.id,
        metadata={
            "event_id": str(review.event_id),
            "changed_fields": sorted(changed_fields),
            "mentions": new_mentions,
        },
    )

    review_id = review.id
    event_id = review.event_id
    event_title = review.event.title if review.event is not None else ""
    is_top_level = review.parent_id is None

    try:
        await db.commit()
    except Exception:
        await db.rollback()
        raise

    loaded = await _load_review_with_author(db, review_id, populate_existing=True)
    replies = (
        (await _load_active_replies(db, [review_id])).get(review_id, []) if is_top_level else []
    )

    if newly_mentioned_user_ids:
        await _dispatch_post_commit(
            hooks.on_review_updated,
            review_id=review_id,
            event_id=event_id,
            event_title=event_title,
            author_id=current_user.id,
            author_name=current_user.full_name,
            newly_mentioned_user_ids=newly_mentioned_user_ids,
        )

    return serialize_review(loaded, replies)


async def soft_delete_review(
    db: AsyncSession,
    *,
    review: Review,
    current_user: User,
) -> None:
    """Soft-delete a review (and its active child replies if top-level)."""
    now = datetime.now(UTC)
    review.deleted_at = now
    review.updated_at = now

    if review.parent_id is None:
        await db.execute(
            update(Review)
            .where(Review.parent_id == review.id, Review.deleted_at.is_(None))
            .values(deleted_at=now, updated_at=now)
        )

    _audit(
        db,
        action="REVIEW_DELETE",
        entity_id=review.id,
        actor_id=current_user.id,
        metadata={
            "event_id": str(review.event_id),
            "parent_id": str(review.parent_id) if review.parent_id is not None else None,
        },
    )

    try:
        await db.commit()
    except Exception:
        await db.rollback()
        raise
