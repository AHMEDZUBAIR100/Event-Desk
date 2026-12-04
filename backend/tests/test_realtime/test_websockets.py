import asyncio
import uuid
from collections.abc import AsyncGenerator, AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
import redis.asyncio as aioredis
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool
from starlette.websockets import WebSocketDisconnect

from app.core.config import settings
from app.core.security import create_access_token, hash_password
from app.db.session import get_db
from app.main import app
from app.models.audit import AuditLog
from app.models.booking import Booking
from app.models.event import Event, EventStatus
from app.models.notification import Notification, NotificationType
from app.models.user import User, UserRole
from app.realtime import manager as realtime_manager
from app.realtime import router as realtime_router
from app.realtime.pubsub import event_channel
from app.tasks.celery_app import celery_app
from app.tasks.notifications import deliver_notification_task


@contextmanager
def _ws_test_client(monkeypatch: pytest.MonkeyPatch | None = None) -> Iterator[TestClient]:
    """Yield a TestClient whose HTTP & WS DB sessions use isolated NullPool engines."""

    async def _get_isolated_db() -> AsyncGenerator[AsyncSession, None]:
        engine = create_async_engine(settings.ASYNC_DATABASE_URL, poolclass=NullPool)
        session_factory = async_sessionmaker(
            bind=engine,
            class_=AsyncSession,
            expire_on_commit=False,
            autoflush=False,
        )
        try:
            async with session_factory() as session:
                try:
                    yield session
                except Exception:
                    await session.rollback()
                    raise
        finally:
            await engine.dispose()

    @asynccontextmanager
    async def _get_isolated_ws_db() -> AsyncIterator[AsyncSession]:
        engine = create_async_engine(settings.ASYNC_DATABASE_URL, poolclass=NullPool)
        session_factory = async_sessionmaker(
            bind=engine,
            class_=AsyncSession,
            expire_on_commit=False,
            autoflush=False,
        )
        try:
            async with session_factory() as session:
                yield session
        finally:
            await engine.dispose()

    original_ws_session = realtime_router.get_ws_db_session
    if monkeypatch is not None:
        monkeypatch.setattr(realtime_router, "get_ws_db_session", _get_isolated_ws_db)
    else:
        realtime_router.get_ws_db_session = _get_isolated_ws_db  # type: ignore[assignment]

    app.dependency_overrides[get_db] = _get_isolated_db
    try:
        with TestClient(app) as tc:
            yield tc
    finally:
        app.dependency_overrides.pop(get_db, None)
        if monkeypatch is None:
            realtime_router.get_ws_db_session = original_ws_session  # type: ignore[assignment]


def _run_db(coro: Any) -> Any:
    return asyncio.run(coro)


async def _seed_event_and_users() -> dict[str, Any]:
    engine = create_async_engine(settings.ASYNC_DATABASE_URL, poolclass=NullPool)
    session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)
    try:
        async with session_factory() as db:
            suffix = uuid.uuid4().hex[:8]
            organizer = User(
                email=f"ws_org_{suffix}@example.com",
                hashed_password=hash_password("TestPassword123!"),
                full_name=f"WS Organizer {suffix}",
                role=UserRole.ORGANIZER,
                is_active=True,
            )
            attendee = User(
                email=f"ws_att_{suffix}@example.com",
                hashed_password=hash_password("TestPassword123!"),
                full_name=f"WS Attendee {suffix}",
                role=UserRole.ATTENDEE,
                is_active=True,
            )
            second_attendee = User(
                email=f"ws_att2_{suffix}@example.com",
                hashed_password=hash_password("TestPassword123!"),
                full_name=f"WS Second {suffix}",
                role=UserRole.ATTENDEE,
                is_active=True,
            )
            inactive = User(
                email=f"ws_inactive_{suffix}@example.com",
                hashed_password=hash_password("TestPassword123!"),
                full_name=f"WS Inactive {suffix}",
                role=UserRole.ATTENDEE,
                is_active=False,
            )
            db.add_all([organizer, attendee, second_attendee, inactive])
            await db.flush()

            event = Event(
                organizer_id=organizer.id,
                title=f"WS Live Event {suffix}",
                description="WebSocket test event",
                venue="Main Hall",
                starts_at=datetime.now(UTC) + timedelta(days=5),
                price=Decimal("40.00"),
                total_tickets=25,
                tickets_available=25,
                status=EventStatus.PUBLISHED,
            )
            draft_event = Event(
                organizer_id=organizer.id,
                title=f"WS Draft Event {suffix}",
                description="Unpublished draft event",
                venue="Draft Hall",
                starts_at=datetime.now(UTC) + timedelta(days=5),
                price=Decimal("40.00"),
                total_tickets=10,
                tickets_available=10,
                status=EventStatus.DRAFT,
            )
            deleted_event = Event(
                organizer_id=organizer.id,
                title=f"WS Deleted Event {suffix}",
                description="Soft deleted",
                venue="Nowhere",
                starts_at=datetime.now(UTC) + timedelta(days=5),
                price=Decimal("40.00"),
                total_tickets=10,
                tickets_available=10,
                status=EventStatus.PUBLISHED,
                deleted_at=datetime.now(UTC),
            )
            db.add_all([event, draft_event, deleted_event])
            await db.commit()
            return {
                "organizer_id": organizer.id,
                "organizer_token": create_access_token(
                    organizer.id, extra_claims={"type": "access"}
                ),
                "attendee_id": attendee.id,
                "attendee_token": create_access_token(attendee.id, extra_claims={"type": "access"}),
                "second_attendee_id": second_attendee.id,
                "second_attendee_token": create_access_token(
                    second_attendee.id, extra_claims={"type": "access"}
                ),
                "inactive_id": inactive.id,
                "inactive_token": create_access_token(inactive.id, extra_claims={"type": "access"}),
                "event_id": event.id,
                "draft_event_id": draft_event.id,
                "deleted_event_id": deleted_event.id,
            }
    finally:
        await engine.dispose()


async def _cleanup_seeded(seeded: dict[str, Any]) -> None:
    engine = create_async_engine(settings.ASYNC_DATABASE_URL, poolclass=NullPool)
    session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)
    try:
        async with session_factory() as db:
            user_ids = [
                seeded["organizer_id"],
                seeded["attendee_id"],
                seeded["second_attendee_id"],
                seeded["inactive_id"],
            ]
            event_ids = [
                seeded["event_id"],
                seeded["draft_event_id"],
                seeded["deleted_event_id"],
            ]
            booking_ids = list(
                (await db.execute(select(Booking.id).where(Booking.event_id.in_(event_ids))))
                .scalars()
                .all()
            )
            if booking_ids:
                await db.execute(
                    delete(AuditLog).where(
                        AuditLog.entity_type == "Booking",
                        AuditLog.entity_id.in_(booking_ids),
                    )
                )
            await db.execute(
                delete(AuditLog).where(
                    AuditLog.entity_type == "Event",
                    AuditLog.entity_id.in_(event_ids),
                )
            )
            await db.execute(delete(AuditLog).where(AuditLog.actor_id.in_(user_ids)))
            await db.execute(delete(Notification).where(Notification.user_id.in_(user_ids)))
            await db.execute(delete(Booking).where(Booking.event_id.in_(event_ids)))
            await db.execute(delete(Event).where(Event.id.in_(event_ids)))
            await db.execute(delete(User).where(User.id.in_(user_ids)))
            await db.commit()
    finally:
        await engine.dispose()


def test_ws_event_availability_rejects_missing_draft_and_deleted_events() -> None:
    """Missing, draft, and soft-deleted events reject /ws/events/{id} connections with 1008."""
    seeded = _run_db(_seed_event_and_users())
    try:
        with _ws_test_client() as tc:
            for bad_id in (
                uuid.uuid4(),
                seeded["draft_event_id"],
                seeded["deleted_event_id"],
            ):
                with tc.websocket_connect(f"/ws/events/{bad_id}") as ws:
                    with pytest.raises(WebSocketDisconnect) as exc_info:
                        ws.receive_text()
                    assert exc_info.value.code == 1008
    finally:
        _run_db(_cleanup_seeded(seeded))


def test_ws_event_availability_broadcasts_on_book_and_cancel_across_subscribers() -> None:
    """Booking and cancelling broadcast {tickets_available} to all subscribed clients."""
    seeded = _run_db(_seed_event_and_users())
    headers = {"Authorization": f"Bearer {seeded['attendee_token']}"}
    event_id = str(seeded["event_id"])

    try:
        with (
            _ws_test_client() as tc,
            tc.websocket_connect(f"/ws/events/{event_id}") as ws1,
            tc.websocket_connect(f"/ws/events/{event_id}") as ws2,
        ):
            # Ping/pong keepalive works
            ws1.send_text("ping")
            assert ws1.receive_text() == "pong"

            # Book 3 tickets -> 22 remaining broadcast to both subscribers
            book_resp = tc.post(
                f"/api/v1/events/{event_id}/bookings",
                headers=headers,
                json={"quantity": 3},
            )
            assert book_resp.status_code == 201
            booking_id = book_resp.json()["id"]

            msg1 = ws1.receive_json()
            msg2 = ws2.receive_json()
            assert msg1 == {
                "type": "tickets_available",
                "event_id": event_id,
                "tickets_available": 22,
            }
            assert msg2 == msg1

            # Cancel booking -> 25 remaining broadcast to both subscribers
            cancel_resp = tc.delete(
                f"/api/v1/bookings/{booking_id}",
                headers=headers,
            )
            assert cancel_resp.status_code == 200

            cancel_msg1 = ws1.receive_json()
            cancel_msg2 = ws2.receive_json()
            assert cancel_msg1 == {
                "type": "tickets_available",
                "event_id": event_id,
                "tickets_available": 25,
            }
            assert cancel_msg2 == cancel_msg1
    finally:
        _run_db(_cleanup_seeded(seeded))


def test_ws_event_capacity_update_broadcasts_tickets_available() -> None:
    """Organizer updating total_tickets broadcasts the new tickets_available over WS."""
    seeded = _run_db(_seed_event_and_users())
    org_headers = {"Authorization": f"Bearer {seeded['organizer_token']}"}
    event_id = str(seeded["event_id"])

    try:
        with (
            _ws_test_client() as tc,
            tc.websocket_connect(f"/ws/events/{event_id}") as ws,
        ):
            patch_resp = tc.patch(
                f"/api/v1/events/{event_id}",
                headers=org_headers,
                json={"total_tickets": 40},
            )
            assert patch_resp.status_code == 200
            assert patch_resp.json()["tickets_available"] == 40

            msg = ws.receive_json()
            assert msg == {
                "type": "tickets_available",
                "event_id": event_id,
                "tickets_available": 40,
            }
    finally:
        _run_db(_cleanup_seeded(seeded))


def test_ws_notifications_auth_and_live_user_isolated_delivery(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """/ws/notifications authenticates first-message token and streams notifications per user."""
    seeded = _run_db(_seed_event_and_users())
    prev_eager = celery_app.conf.task_always_eager
    prev_propagates = celery_app.conf.task_eager_propagates
    celery_app.conf.task_always_eager = True
    celery_app.conf.task_eager_propagates = True
    monkeypatch.setattr(settings, "SMTP_ENABLED", False)

    expired_token = create_access_token(
        seeded["attendee_id"],
        expires_delta=timedelta(minutes=-5),
        extra_claims={"type": "access"},
    )
    short_lived_token = create_access_token(
        seeded["attendee_id"],
        expires_delta=timedelta(seconds=1),
        extra_claims={"type": "access"},
    )

    try:
        with _ws_test_client(monkeypatch) as tc:
            # Disallowed Origin is rejected with 1008
            with tc.websocket_connect(
                "/ws/notifications",
                headers={"Origin": "https://evil.example"},
            ) as bad_origin_ws:
                with pytest.raises(WebSocketDisconnect) as exc_info:
                    bad_origin_ws.receive_text()
                assert exc_info.value.code == 1008

            # Invalid first-message payloads are rejected with 1008
            for auth_frame in (
                {"type": "wrong", "token": seeded["attendee_token"]},
                {"type": "auth", "token": "not-a-jwt"},
                {"type": "auth", "token": expired_token},
                {"type": "auth", "token": seeded["inactive_token"]},
            ):
                with tc.websocket_connect("/ws/notifications") as bad_ws:
                    bad_ws.send_json(auth_frame)
                    with pytest.raises(WebSocketDisconnect) as exc_info:
                        bad_ws.receive_text()
                    assert exc_info.value.code == 1008

            # Open connection closes with 1008 once JWT expires
            with tc.websocket_connect("/ws/notifications") as expiring_ws:
                expiring_ws.send_json({"type": "auth", "token": short_lived_token})
                with pytest.raises(WebSocketDisconnect) as exc_info:
                    expiring_ws.receive_text()
                assert exc_info.value.code == 1008

            # Valid connections for two distinct users
            with (
                tc.websocket_connect("/ws/notifications") as ws1,
                tc.websocket_connect("/ws/notifications") as ws2,
            ):
                ws1.send_json({"type": "auth", "token": seeded["attendee_token"]})
                ws2.send_json({"type": "auth", "token": seeded["second_attendee_token"]})
                ws1.send_text("ping")
                assert ws1.receive_text() == "pong"
                ws2.send_text("ping")
                assert ws2.receive_text() == "pong"

                notif_id = deliver_notification_task.delay(
                    user_id=str(seeded["attendee_id"]),
                    notification_type=NotificationType.MENTION.value,
                    title="Live Mention",
                    body="Someone mentioned you live!",
                    data={"event_id": str(seeded["event_id"])},
                ).get()
                assert notif_id is not None

                received = ws1.receive_json()
                assert received["id"] == notif_id
                assert received["user_id"] == str(seeded["attendee_id"])
                assert received["type"] == NotificationType.MENTION.value
                assert received["title"] == "Live Mention"
                assert received["is_read"] is False

                # Deliver a second notification to user2 so we verify ws2 only gets user2's
                notif2_id = deliver_notification_task.delay(
                    user_id=str(seeded["second_attendee_id"]),
                    notification_type=NotificationType.NEW_REVIEW.value,
                    title="User Two Only",
                    body="Targeted to user two.",
                ).get()
                received2 = ws2.receive_json()
                assert received2["id"] == notif2_id
                assert received2["user_id"] == str(seeded["second_attendee_id"])
    finally:
        celery_app.conf.task_always_eager = prev_eager
        celery_app.conf.task_eager_propagates = prev_propagates
        _run_db(_cleanup_seeded(seeded))


def test_ws_dual_channel_booking_end_to_end(monkeypatch: pytest.MonkeyPatch) -> None:
    """Single HTTP booking triggers live updates on both /ws/events/{id} and /ws/notifications."""
    seeded = _run_db(_seed_event_and_users())
    prev_eager = celery_app.conf.task_always_eager
    prev_propagates = celery_app.conf.task_eager_propagates
    celery_app.conf.task_always_eager = True
    celery_app.conf.task_eager_propagates = True
    monkeypatch.setattr(settings, "SMTP_ENABLED", False)

    event_id = str(seeded["event_id"])
    headers = {"Authorization": f"Bearer {seeded['attendee_token']}"}

    try:
        with (
            _ws_test_client(monkeypatch) as tc,
            tc.websocket_connect(f"/ws/events/{event_id}") as event_ws,
            tc.websocket_connect("/ws/notifications") as notif_ws,
        ):
            notif_ws.send_json({"type": "auth", "token": seeded["attendee_token"]})
            notif_ws.send_text("ping")
            assert notif_ws.receive_text() == "pong"

            resp = tc.post(
                f"/api/v1/events/{event_id}/bookings",
                headers=headers,
                json={"quantity": 2},
            )
            assert resp.status_code == 201
            booking_id = resp.json()["id"]

            avail_msg = event_ws.receive_json()
            assert avail_msg == {
                "type": "tickets_available",
                "event_id": event_id,
                "tickets_available": 23,
            }

            notif_msg = notif_ws.receive_json()
            assert notif_msg["type"] == NotificationType.BOOKING_CONFIRMED.value
            assert notif_msg["user_id"] == str(seeded["attendee_id"])
            assert notif_msg["data"]["booking_id"] == booking_id
            assert notif_msg["data"]["quantity"] == 2
    finally:
        celery_app.conf.task_always_eager = prev_eager
        celery_app.conf.task_eager_propagates = prev_propagates
        _run_db(_cleanup_seeded(seeded))


def test_ws_db_session_closed_before_streaming(monkeypatch: pytest.MonkeyPatch) -> None:
    """Handshake DB session is closed BEFORE Redis streaming starts (no DB pool leak)."""
    seeded = _run_db(_seed_event_and_users())
    lifecycle_events: list[str] = []

    @asynccontextmanager
    async def tracked_ws_session() -> AsyncIterator[AsyncSession]:
        lifecycle_events.append("db_open")
        engine = create_async_engine(settings.ASYNC_DATABASE_URL, poolclass=NullPool)
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)
        try:
            async with session_factory() as session:
                yield session
        finally:
            await engine.dispose()
            lifecycle_events.append("db_closed")

    async def fake_stream(websocket: Any, channel: str) -> None:
        lifecycle_events.append(f"stream:{channel}")
        await websocket.accept()
        await websocket.close(code=1000)

    monkeypatch.setattr(realtime_router, "get_ws_db_session", tracked_ws_session)
    monkeypatch.setattr(realtime_router, "stream_redis_channel", fake_stream)

    try:
        with TestClient(app) as tc, tc.websocket_connect(f"/ws/events/{seeded['event_id']}"):
            pass

        assert lifecycle_events[:2] == ["db_open", "db_closed"]
        assert lifecycle_events[2] == f"stream:{event_channel(seeded['event_id'])}"
    finally:
        _run_db(_cleanup_seeded(seeded))


def test_ws_handles_redis_subscribe_error_gracefully(monkeypatch: pytest.MonkeyPatch) -> None:
    """Redis subscribe failure closes the WebSocket cleanly without leaking manager entries."""
    seeded = _run_db(_seed_event_and_users())
    channel = event_channel(seeded["event_id"])

    class BrokenPubSub:
        async def subscribe(self, _channel: str) -> None:
            raise OSError("Simulated Redis failure")

        async def aclose(self) -> None:
            return None

    class BrokenRedis:
        def pubsub(self) -> BrokenPubSub:
            return BrokenPubSub()

        async def aclose(self) -> None:
            return None

    monkeypatch.setattr(aioredis, "from_url", lambda *_args, **_kwargs: BrokenRedis())

    try:
        with (
            _ws_test_client(monkeypatch) as tc,
            pytest.raises(WebSocketDisconnect),
            tc.websocket_connect(f"/ws/events/{seeded['event_id']}"),
        ):
            pass
        assert realtime_manager.manager.active_count(channel) == 0
    finally:
        _run_db(_cleanup_seeded(seeded))
