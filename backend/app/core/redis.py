import asyncio
import contextlib
from weakref import WeakKeyDictionary

import redis.asyncio as aioredis

from app.core.config import settings

_redis_clients: WeakKeyDictionary[asyncio.AbstractEventLoop, aioredis.Redis] = WeakKeyDictionary()


def get_redis() -> aioredis.Redis:
    """Return a shared async Redis client bound to the current running event loop."""
    loop = asyncio.get_running_loop()
    client = _redis_clients.get(loop)
    if client is None:
        client = aioredis.from_url(
            settings.REDIS_URL,
            decode_responses=True,
            socket_connect_timeout=2,
            socket_timeout=5,
        )
        _redis_clients[loop] = client
    return client


async def close_redis() -> None:
    """Close the shared async Redis client for the current running event loop, if any."""
    loop = asyncio.get_running_loop()
    client = _redis_clients.pop(loop, None)
    if client is not None:
        with contextlib.suppress(Exception):
            await client.aclose()
