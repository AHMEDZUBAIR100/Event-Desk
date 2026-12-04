"""Post-commit side-effect hooks for review lifecycle events (ADR 003).

These hooks are invoked strictly *after* the database transaction commits.
"""

import asyncio
import uuid

from app.models.notification import NotificationType
from app.tasks.notifications import deliver_notification_task


async def on_review_created(
    *,
    review_id: uuid.UUID,
    event_id: uuid.UUID,
    event_title: str,
    organizer_id: uuid.UUID,
    author_id: uuid.UUID,
    author_name: str,
    rating: int,
    mentioned_user_ids: list[uuid.UUID],
) -> None:
    """Notify the event organizer of a new review and notify any @mentioned users."""
    if organizer_id != author_id:
        await asyncio.to_thread(
            deliver_notification_task.delay,
            user_id=str(organizer_id),
            notification_type=NotificationType.NEW_REVIEW.value,
            title=f"New review on {event_title}",
            body=f"{author_name} rated '{event_title}' {rating}/5.",
            data={
                "review_id": str(review_id),
                "event_id": str(event_id),
                "author_id": str(author_id),
                "rating": rating,
                "dedupe_key": f"new_review:{review_id}",
            },
        )

    for mentioned_id in mentioned_user_ids:
        if mentioned_id == author_id:
            continue
        await asyncio.to_thread(
            deliver_notification_task.delay,
            user_id=str(mentioned_id),
            notification_type=NotificationType.MENTION.value,
            title=f"Mentioned in a review on {event_title}",
            body=f"{author_name} mentioned you in a review on '{event_title}'.",
            data={
                "review_id": str(review_id),
                "event_id": str(event_id),
                "author_id": str(author_id),
                "dedupe_key": f"mention:{review_id}:{mentioned_id}",
            },
        )


async def on_review_reply_created(
    *,
    reply_id: uuid.UUID,
    parent_review_id: uuid.UUID,
    event_id: uuid.UUID,
    event_title: str,
    parent_author_id: uuid.UUID,
    author_id: uuid.UUID,
    author_name: str,
    mentioned_user_ids: list[uuid.UUID],
) -> None:
    """Notify the parent review author (if not already mentioned) and @mentioned users."""
    mentioned_set = set(mentioned_user_ids)
    if parent_author_id != author_id and parent_author_id not in mentioned_set:
        await asyncio.to_thread(
            deliver_notification_task.delay,
            user_id=str(parent_author_id),
            notification_type=NotificationType.NEW_REVIEW.value,
            title=f"New reply to your review on {event_title}",
            body=f"{author_name} replied to your review on '{event_title}'.",
            data={
                "review_id": str(reply_id),
                "parent_review_id": str(parent_review_id),
                "event_id": str(event_id),
                "author_id": str(author_id),
                "dedupe_key": f"review_reply:{reply_id}",
            },
        )

    for mentioned_id in mentioned_user_ids:
        if mentioned_id == author_id:
            continue
        await asyncio.to_thread(
            deliver_notification_task.delay,
            user_id=str(mentioned_id),
            notification_type=NotificationType.MENTION.value,
            title=f"Mentioned in a reply on {event_title}",
            body=f"{author_name} mentioned you in a reply on '{event_title}'.",
            data={
                "review_id": str(reply_id),
                "parent_review_id": str(parent_review_id),
                "event_id": str(event_id),
                "author_id": str(author_id),
                "dedupe_key": f"mention:{reply_id}:{mentioned_id}",
            },
        )


async def on_review_updated(
    *,
    review_id: uuid.UUID,
    event_id: uuid.UUID,
    event_title: str,
    author_id: uuid.UUID,
    author_name: str,
    newly_mentioned_user_ids: list[uuid.UUID],
) -> None:
    """Notify users newly @mentioned during a review or reply edit."""
    for mentioned_id in newly_mentioned_user_ids:
        if mentioned_id == author_id:
            continue
        await asyncio.to_thread(
            deliver_notification_task.delay,
            user_id=str(mentioned_id),
            notification_type=NotificationType.MENTION.value,
            title=f"Mentioned in a review on {event_title}",
            body=f"{author_name} mentioned you in '{event_title}'.",
            data={
                "review_id": str(review_id),
                "event_id": str(event_id),
                "author_id": str(author_id),
            },
        )
