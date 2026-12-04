import logging
import time
import uuid
from collections.abc import Callable, Coroutine
from typing import Any

import redis.asyncio as aioredis
from fastapi import HTTPException, Request, status

from app.core.config import settings
from app.core.redis import get_redis

logger = logging.getLogger(__name__)

_SLIDING_WINDOW_LUA = """
local key = KEYS[1]
local now = tonumber(ARGV[1])
local window = tonumber(ARGV[2])
local limit = tonumber(ARGV[3])
local member = ARGV[4]

redis.call('ZREMRANGEBYSCORE', key, '-inf', now - window)
local count = redis.call('ZCARD', key)
if count >= limit then
    local oldest = redis.call('ZRANGE', key, 0, 0, 'WITHSCORES')
    local retry_after = math.ceil(window)
    if oldest[2] then
        retry_after = math.max(1, math.ceil(window - (now - tonumber(oldest[2]))))
    end
    return {0, retry_after}
end

redis.call('ZADD', key, now, member)
redis.call('EXPIRE', key, math.max(1, math.ceil(window)))
return {1, 0}
"""


def _client_ip(request: Request) -> str:
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def rate_limit_auth(bucket: str) -> Callable[[Request], Coroutine[Any, Any, None]]:
    """Return a FastAPI dependency enforcing a Redis sliding-window rate limit."""

    async def _dependency(request: Request) -> None:
        limit = settings.AUTH_RATE_LIMIT_MAX_REQUESTS
        window = settings.AUTH_RATE_LIMIT_WINDOW_SECONDS
        if limit <= 0 or window <= 0:
            return

        ip = _client_ip(request)
        key = f"ratelimit:auth:{bucket}:{ip}"
        now = time.time()
        member = f"{now}:{uuid.uuid4().hex}"

        try:
            client = get_redis()
            allowed, retry_after = await client.eval(  # type: ignore[misc]
                _SLIDING_WINDOW_LUA,
                1,
                key,
                str(now),
                str(window),
                str(limit),
                member,
            )
        except (aioredis.RedisError, OSError) as exc:
            logger.warning("Auth rate limiter skipped due to Redis error: %s", exc)
            return

        if int(allowed) == 0:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many authentication requests. Please try again later.",
                headers={"Retry-After": str(int(retry_after))},
            )

    return _dependency
