import asyncio
import contextlib
import logging
from collections import defaultdict

import redis.asyncio as aioredis
from fastapi import WebSocket, WebSocketDisconnect, status

from app.core.config import settings

logger = logging.getLogger(__name__)


class ConnectionManager:
    """Tracks active WebSocket connections per Redis pub/sub channel."""

    def __init__(self) -> None:
        self._connections: dict[str, set[WebSocket]] = defaultdict(set)

    def register(self, channel: str, websocket: WebSocket) -> None:
        self._connections[channel].add(websocket)

    def unregister(self, channel: str, websocket: WebSocket) -> None:
        sockets = self._connections.get(channel)
        if not sockets:
            return
        sockets.discard(websocket)
        if not sockets:
            self._connections.pop(channel, None)

    def active_count(self, channel: str) -> int:
        return len(self._connections.get(channel, ()))


manager = ConnectionManager()


async def stream_redis_channel(websocket: WebSocket, channel: str) -> None:
    """Subscribe to ``channel`` in Redis, accept the WebSocket, and forward messages."""
    redis_client = aioredis.from_url(
        settings.REDIS_URL,
        decode_responses=True,
        socket_connect_timeout=2,
        socket_timeout=5,
    )
    pubsub = redis_client.pubsub()
    try:
        # Subscribe BEFORE accepting so no publish immediately after connect is missed.
        await pubsub.subscribe(channel)
    except (aioredis.RedisError, OSError) as exc:
        logger.warning("Redis subscribe failed for channel %s: %s", channel, exc)
        with contextlib.suppress(Exception):
            await pubsub.aclose()
        with contextlib.suppress(Exception):
            await redis_client.aclose()
        await websocket.close(code=status.WS_1011_INTERNAL_ERROR)
        return

    await websocket.accept()
    manager.register(channel, websocket)

    async def _forward_messages() -> None:
        while True:
            message = await pubsub.get_message(
                ignore_subscribe_messages=True,
                timeout=0.2,
            )
            if message is not None and message.get("type") == "message":
                await websocket.send_text(str(message["data"]))

    async def _receive_messages() -> None:
        try:
            while True:
                incoming = await websocket.receive_text()
                if incoming == "ping":
                    await websocket.send_text("pong")
        except WebSocketDisconnect:
            return

    forward_task = asyncio.create_task(_forward_messages())
    receive_task = asyncio.create_task(_receive_messages())
    try:
        done, pending = await asyncio.wait(
            {forward_task, receive_task},
            return_when=asyncio.FIRST_COMPLETED,
        )
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)

        # If the Redis forwarding task errored, close the socket so clients reconnect.
        if forward_task in done and not forward_task.cancelled():
            exc = forward_task.exception()
            if exc is not None:
                logger.warning("Redis stream interrupted on channel %s: %s", channel, exc)
                with contextlib.suppress(Exception):
                    await websocket.close(code=status.WS_1011_INTERNAL_ERROR)
    finally:
        for task in (forward_task, receive_task):
            if not task.done():
                task.cancel()
        await asyncio.gather(forward_task, receive_task, return_exceptions=True)
        manager.unregister(channel, websocket)
        with contextlib.suppress(Exception):
            await pubsub.unsubscribe(channel)
        with contextlib.suppress(Exception):
            await pubsub.aclose()
        with contextlib.suppress(Exception):
            await redis_client.aclose()
