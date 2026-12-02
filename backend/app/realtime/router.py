import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

import jwt
from fastapi import APIRouter, Query, WebSocket, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.session import AsyncSessionLocal
from app.models.event import Event, EventStatus
from app.models.user import User
from app.realtime.manager import stream_redis_channel
from app.realtime.pubsub import event_channel, notifications_channel

router = APIRouter(tags=["WebSockets"])


@asynccontextmanager
async def get_ws_db_session() -> AsyncIterator[AsyncSession]:
    """Open a short-lived DB session for WebSocket handshake checks only.

    Keeping WebSocket DB sessions strictly scoped to the handshake prevents
    long-lived WebSocket connections from exhausting the SQLAlchemy pool.
    """
    async with AsyncSessionLocal() as session:
        try:
            yield session
        finally:
            await session.close()


async def _authenticate_ws_token(
    token: str | None,
    db: AsyncSession,
) -> User | None:
    """Validate a JWT access token from query string and return an active user."""
    if not token:
        return None
    try:
        payload = jwt.decode(
            token,
            settings.SECRET_KEY,
            algorithms=[settings.ALGORITHM],
        )
        user_id_str = payload.get("sub")
        if not user_id_str:
            return None
        user_id = uuid.UUID(str(user_id_str))
    except (jwt.PyJWTError, ValueError):
        return None

    stmt = select(User).where(
        User.id == user_id,
        User.deleted_at.is_(None),
        User.is_active.is_(True),
    )
    return (await db.execute(stmt)).scalar_one_or_none()


@router.websocket("/ws/events/{event_id}")
async def event_availability_ws(
    websocket: WebSocket,
    event_id: uuid.UUID,
) -> None:
    """Stream real-time ``{tickets_available}`` updates for a non-draft, non-deleted event."""
    async with get_ws_db_session() as db:
        event_exists = (
            await db.execute(
                select(Event.id).where(
                    Event.id == event_id,
                    Event.deleted_at.is_(None),
                    Event.status != EventStatus.DRAFT,
                )
            )
        ).scalar_one_or_none()

    if event_exists is None:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    await stream_redis_channel(websocket, event_channel(event_id))


@router.websocket("/ws/notifications")
async def notifications_ws(
    websocket: WebSocket,
    token: Annotated[str | None, Query()] = None,
) -> None:
    """Stream real-time notifications to the authenticated user via ``?token=``."""
    async with get_ws_db_session() as db:
        user = await _authenticate_ws_token(token, db)
        user_id = user.id if user is not None else None

    if user_id is None:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    await stream_redis_channel(websocket, notifications_channel(user_id))
