import asyncio
import contextlib
import json
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import jwt
from fastapi import APIRouter, WebSocket, WebSocketDisconnect, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.session import AsyncSessionLocal
from app.models.event import Event, EventStatus
from app.models.user import User
from app.realtime.manager import stream_redis_channel
from app.realtime.pubsub import event_channel, notifications_channel

router = APIRouter(tags=["WebSockets"])

_WS_AUTH_TIMEOUT_SECONDS = 5.0
_WS_SESSION_CHECK_INTERVAL_SECONDS = 30.0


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


def _is_allowed_ws_origin(websocket: WebSocket) -> bool:
    """Verify WebSocket Origin header against BACKEND_CORS_ORIGINS when present."""
    origin = websocket.headers.get("origin")
    if origin is None:
        return True

    allowed = {o.rstrip("/") for o in settings.BACKEND_CORS_ORIGINS}
    if "*" in allowed:
        return True
    return origin.rstrip("/") in allowed


async def _reject_ws_policy(websocket: WebSocket, *, already_accepted: bool = False) -> None:
    """Accept if needed and close with 1008 so clients reliably observe close code 1008."""
    if not already_accepted:
        with contextlib.suppress(Exception):
            await websocket.accept()
    with contextlib.suppress(Exception):
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)


def _decode_ws_access_token(token: str | None) -> tuple[uuid.UUID, float] | None:
    """Decode and validate an access JWT, returning ``(user_id, exp_timestamp)``."""
    if not token:
        return None
    try:
        payload = jwt.decode(
            token,
            settings.SECRET_KEY,
            algorithms=[settings.ALGORITHM],
        )
        if payload.get("type") != "access":
            return None
        user_id_str = payload.get("sub")
        exp = payload.get("exp")
        if not user_id_str or exp is None:
            return None
        return uuid.UUID(str(user_id_str)), float(exp)
    except (jwt.PyJWTError, ValueError, TypeError):
        return None


async def _authenticate_ws_token(
    token: str | None,
    db: AsyncSession,
) -> tuple[User, float] | None:
    """Validate a JWT access token and return the active non-deleted user and ``exp``."""
    decoded = _decode_ws_access_token(token)
    if decoded is None:
        return None
    user_id, exp = decoded

    stmt = select(User).where(
        User.id == user_id,
        User.deleted_at.is_(None),
        User.is_active.is_(True),
    )
    user = (await db.execute(stmt)).scalar_one_or_none()
    if user is None:
        return None
    return user, exp


async def _is_user_still_active(user_id: uuid.UUID) -> bool:
    """Check in a short-lived DB session that the user remains active and non-deleted."""
    async with get_ws_db_session() as db:
        stmt = select(User.id).where(
            User.id == user_id,
            User.deleted_at.is_(None),
            User.is_active.is_(True),
        )
        return (await db.execute(stmt)).scalar_one_or_none() is not None


@router.websocket("/ws/events/{event_id}")
async def event_availability_ws(
    websocket: WebSocket,
    event_id: uuid.UUID,
) -> None:
    """Stream real-time ``{tickets_available}`` updates for a non-draft, non-deleted event."""
    if not _is_allowed_ws_origin(websocket):
        await _reject_ws_policy(websocket)
        return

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
        await _reject_ws_policy(websocket)
        return

    await stream_redis_channel(websocket, event_channel(event_id))


@router.websocket("/ws/notifications")
async def notifications_ws(websocket: WebSocket) -> None:
    """Stream real-time notifications after first-message JWT authentication."""
    if not _is_allowed_ws_origin(websocket):
        await _reject_ws_policy(websocket)
        return

    await websocket.accept()

    try:
        raw_auth = await asyncio.wait_for(
            websocket.receive_text(),
            timeout=_WS_AUTH_TIMEOUT_SECONDS,
        )
        auth_payload = json.loads(raw_auth)
    except (TimeoutError, WebSocketDisconnect, json.JSONDecodeError, ValueError):
        await _reject_ws_policy(websocket, already_accepted=True)
        return

    if not isinstance(auth_payload, dict) or auth_payload.get("type") != "auth":
        await _reject_ws_policy(websocket, already_accepted=True)
        return

    token = auth_payload.get("token")
    if not isinstance(token, str) or not token:
        await _reject_ws_policy(websocket, already_accepted=True)
        return

    async with get_ws_db_session() as db:
        auth_result = await _authenticate_ws_token(token, db)

    if auth_result is None:
        await _reject_ws_policy(websocket, already_accepted=True)
        return

    user, initial_exp = auth_result
    user_id = user.id
    state = {"exp": initial_exp}

    async def _handle_client_frame(raw_frame: str) -> bool:
        try:
            payload = json.loads(raw_frame)
        except (json.JSONDecodeError, ValueError):
            return True

        if not isinstance(payload, dict) or payload.get("type") != "auth":
            return True

        new_token = payload.get("token")
        decoded = _decode_ws_access_token(new_token if isinstance(new_token, str) else None)
        if decoded is None or decoded[0] != user_id:
            await _reject_ws_policy(websocket, already_accepted=True)
            return False

        if not await _is_user_still_active(user_id):
            await _reject_ws_policy(websocket, already_accepted=True)
            return False

        state["exp"] = decoded[1]
        return True

    async def _watch_token_and_user_status() -> None:
        while True:
            remaining = state["exp"] - time.time()
            if remaining <= 0:
                await _reject_ws_policy(websocket, already_accepted=True)
                return

            await asyncio.sleep(min(_WS_SESSION_CHECK_INTERVAL_SECONDS, remaining))
            if state["exp"] <= time.time():
                await _reject_ws_policy(websocket, already_accepted=True)
                return

            if not await _is_user_still_active(user_id):
                await _reject_ws_policy(websocket, already_accepted=True)
                return

    await stream_redis_channel(
        websocket,
        notifications_channel(user_id),
        already_accepted=True,
        on_text_message=_handle_client_frame,
        watcher_coro=_watch_token_and_user_status,
    )
