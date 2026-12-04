import asyncio
import contextlib
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

import anyio
import redis.asyncio as aioredis
from fastapi import WebSocket, WebSocketDisconnect, status

from app.core.config import settings

logger = logging.getLogger(__name__)


@dataclass
class _ChannelSubscription:
    channel: str
    loop: asyncio.AbstractEventLoop
    sockets: set[WebSocket] = field(default_factory=set)
    redis_client: aioredis.Redis | None = None
    pubsub: aioredis.client.PubSub | None = None
    listener_task: asyncio.Task[None] | None = None
    closed_event: asyncio.Event = field(default_factory=asyncio.Event)
    stream_error: BaseException | None = None


class ConnectionManager:
    """Multiplexes one Redis pub/sub subscription per active channel across WebSockets."""

    def __init__(self) -> None:
        self._channels: dict[str, _ChannelSubscription] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    def _get_lock(self, channel: str) -> asyncio.Lock:
        lock = self._locks.get(channel)
        if lock is None:
            lock = asyncio.Lock()
            self._locks[channel] = lock
        return lock

    def active_count(self, channel: str) -> int:
        sub = self._channels.get(channel)
        return len(sub.sockets) if sub is not None else 0

    async def _listen_channel(self, sub: _ChannelSubscription) -> None:
        """Read messages from a single Redis pub/sub subscription and fan out to sockets."""
        assert sub.pubsub is not None
        try:
            async for message in sub.pubsub.listen():
                if message is None or message.get("type") != "message":
                    continue
                text_data = str(message["data"])
                for ws in list(sub.sockets):
                    try:
                        await ws.send_text(text_data)
                    except (WebSocketDisconnect, RuntimeError, OSError):
                        # Broken sockets will be cleaned up by their receive loop.
                        logger.debug("Failed sending WS frame on channel %s", sub.channel)
        except asyncio.CancelledError:
            raise
        except (aioredis.RedisError, OSError) as exc:
            sub.stream_error = exc
            logger.warning("Redis stream interrupted on channel %s: %s", sub.channel, exc)
            for ws in list(sub.sockets):
                with contextlib.suppress(Exception):
                    await ws.close(code=status.WS_1011_INTERNAL_ERROR)
        finally:
            sub.closed_event.set()

    async def _ensure_subscribed(self, channel: str) -> _ChannelSubscription:
        running_loop = asyncio.get_running_loop()
        lock = self._get_lock(channel)
        async with lock:
            existing = self._channels.get(channel)
            if existing is not None:
                if existing.loop is running_loop and not existing.closed_event.is_set():
                    return existing
                self._channels.pop(channel, None)

            redis_client = aioredis.from_url(
                settings.REDIS_URL,
                decode_responses=True,
                socket_connect_timeout=2,
                socket_timeout=5,
            )
            pubsub = redis_client.pubsub()
            try:
                await pubsub.subscribe(channel)
            except Exception:
                with contextlib.suppress(Exception):
                    await pubsub.aclose()
                with contextlib.suppress(Exception):
                    await redis_client.aclose()
                raise

            sub = _ChannelSubscription(
                channel=channel,
                loop=running_loop,
                redis_client=redis_client,
                pubsub=pubsub,
            )
            sub.listener_task = asyncio.create_task(self._listen_channel(sub))
            self._channels[channel] = sub
            return sub

    async def register_and_subscribe(
        self,
        channel: str,
        websocket: WebSocket,
        *,
        already_accepted: bool = False,
    ) -> _ChannelSubscription:
        sub = await self._ensure_subscribed(channel)
        if not already_accepted:
            await websocket.accept()
        sub.sockets.add(websocket)
        return sub

    async def unregister(self, channel: str, websocket: WebSocket) -> None:
        sub = self._channels.get(channel)
        if sub is None:
            return
        sub.sockets.discard(websocket)
        if not sub.sockets:
            self._channels.pop(channel, None)
            self._locks.pop(channel, None)
            await self._teardown_subscription(sub)

    async def _teardown_subscription(self, sub: _ChannelSubscription) -> None:
        if sub.listener_task is not None and not sub.listener_task.done():
            sub.listener_task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await sub.listener_task
        if sub.pubsub is not None:
            with contextlib.suppress(Exception):
                await sub.pubsub.unsubscribe(sub.channel)
            with contextlib.suppress(Exception):
                await sub.pubsub.aclose()
        if sub.redis_client is not None:
            with contextlib.suppress(Exception):
                await sub.redis_client.aclose()

    async def shutdown(self) -> None:
        """Close all active channel subscriptions cleanly during app shutdown."""
        subs = list(self._channels.values())
        self._channels.clear()
        self._locks.clear()
        for sub in subs:
            await self._teardown_subscription(sub)


manager = ConnectionManager()


async def stream_redis_channel(
    websocket: WebSocket,
    channel: str,
    *,
    already_accepted: bool = False,
    on_text_message: Callable[[str], Awaitable[bool]] | None = None,
    watcher_coro: Callable[[], Awaitable[None]] | None = None,
) -> None:
    """Subscribe to ``channel`` via the shared manager and stream frames to ``websocket``."""
    try:
        sub = await manager.register_and_subscribe(
            channel,
            websocket,
            already_accepted=already_accepted,
        )
    except (aioredis.RedisError, OSError) as exc:
        logger.warning("Redis subscribe failed for channel %s: %s", channel, exc)
        with contextlib.suppress(Exception):
            await websocket.close(code=status.WS_1011_INTERNAL_ERROR)
        return

    async def _receive_messages() -> None:
        try:
            while True:
                incoming = await websocket.receive_text()
                if incoming == "ping":
                    await websocket.send_text("pong")
                    continue
                if on_text_message is not None:
                    keep_open = await on_text_message(incoming)
                    if not keep_open:
                        return
        except WebSocketDisconnect:
            return

    try:
        async with anyio.create_task_group() as tg:

            async def _run_receive() -> None:
                await _receive_messages()
                tg.cancel_scope.cancel()

            async def _run_closed() -> None:
                await sub.closed_event.wait()
                tg.cancel_scope.cancel()

            tg.start_soon(_run_receive)
            tg.start_soon(_run_closed)

            if watcher_coro is not None:

                async def _run_watcher() -> None:
                    await watcher_coro()
                    tg.cancel_scope.cancel()

                tg.start_soon(_run_watcher)
    finally:
        with anyio.CancelScope(shield=True):
            await manager.unregister(channel, websocket)
