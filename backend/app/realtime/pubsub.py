import json
import logging
import uuid
from typing import Any

import redis
import redis.asyncio as aioredis

from app.core.config import settings

logger = logging.getLogger(__name__)


def event_channel(event_id: uuid.UUID | str) -> str:
    """Return the Redis pub/sub channel name for an event's ticket availability."""
    return f"eventdesk:events:{event_id}"


def notifications_channel(user_id: uuid.UUID | str) -> str:
    """Return the Redis pub/sub channel name for a user's live notifications."""
    return f"eventdesk:notifications:{user_id}"


async def publish_event_availability(
    *,
    event_id: uuid.UUID,
    tickets_available: int,
) -> None:
    """Publish updated ``tickets_available`` to Redis pub/sub after transaction commit."""
    payload = json.dumps(
        {
            "type": "tickets_available",
            "event_id": str(event_id),
            "tickets_available": tickets_available,
        }
    )
    client = aioredis.from_url(
        settings.REDIS_URL,
        decode_responses=True,
        socket_connect_timeout=2,
        socket_timeout=2,
    )
    try:
        await client.publish(event_channel(event_id), payload)
    except (aioredis.RedisError, OSError) as exc:
        logger.warning("Failed to publish event availability for %s: %s", event_id, exc)
    finally:
        await client.aclose()


async def publish_user_notification(
    *,
    user_id: uuid.UUID,
    payload: dict[str, Any],
) -> None:
    """Publish a live notification payload to a user's Redis pub/sub channel."""
    serialized = json.dumps(payload)
    client = aioredis.from_url(
        settings.REDIS_URL,
        decode_responses=True,
        socket_connect_timeout=2,
        socket_timeout=2,
    )
    try:
        await client.publish(notifications_channel(user_id), serialized)
    except (aioredis.RedisError, OSError) as exc:
        logger.warning("Failed to publish live notification for %s: %s", user_id, exc)
    finally:
        await client.aclose()


def publish_user_notification_sync(
    *,
    user_id: uuid.UUID,
    payload: dict[str, Any],
) -> None:
    """Synchronous Redis pub/sub notification publisher for Celery tasks."""
    serialized = json.dumps(payload)
    client = redis.Redis.from_url(
        settings.REDIS_URL,
        decode_responses=True,
        socket_connect_timeout=2,
        socket_timeout=2,
    )
    try:
        client.publish(notifications_channel(user_id), serialized)
    except (redis.RedisError, OSError) as exc:
        logger.warning("Failed to publish live notification (sync) for %s: %s", user_id, exc)
    finally:
        client.close()
