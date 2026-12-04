import inspect
import smtplib
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Self

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.bookings import service as booking_service
from app.core.config import settings
from app.models.booking import Booking, BookingStatus
from app.models.event import EventStatus
from app.models.notification import Notification, NotificationType
from app.models.user import User
from app.notifications import service as notification_service
from app.reviews import service as review_service
from app.schemas.bookings import BookingCreate
from app.schemas.events import EventUpdate
from app.schemas.reviews import ReviewCreate
from app.tasks.maintenance import (
    collect_upcoming_reminder_targets,
    complete_finished_events,
)
from app.tasks.notifications import deliver_notification_task, send_email_notification

# ---------------------------------------------------------------------------
# Service & Celery task unit tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_create_notification_service_all_day4_types(
    db_session: AsyncSession,
    attendee_user: User,
) -> None:
    """create_notification() persists each Day 4 notification type with is_read=False."""
    for notif_type in (
        NotificationType.BOOKING_CONFIRMED,
        NotificationType.EVENT_CANCELLED,
        NotificationType.NEW_REVIEW,
        NotificationType.MENTION,
    ):
        notif = await notification_service.create_notification(
            db_session,
            user_id=attendee_user.id,
            notification_type=notif_type,
            title=f"Title {notif_type.value}",
            body=f"Body {notif_type.value}",
            data={"kind": notif_type.value},
        )
        assert notif.id is not None
        assert notif.type == notif_type
        assert notif.is_read is False
        assert notif.data == {"kind": notif_type.value}


@pytest.mark.asyncio
async def test_deliver_notification_task_eager_and_skips_inactive(
    db_session: AsyncSession,
    attendee_user: User,
    deactivated_user: User,
) -> None:
    """Celery task creates DB notifications for active users and skips inactive/missing ones."""
    res_ok = deliver_notification_task.delay(
        user_id=str(attendee_user.id),
        notification_type=NotificationType.MENTION.value,
        title="You were mentioned",
        body="Someone mentioned you.",
        data={"source": "unit"},
    )
    created_id = res_ok.get()
    assert created_id is not None

    row = (
        await db_session.execute(
            select(Notification).where(Notification.id == uuid.UUID(created_id))
        )
    ).scalar_one()
    assert row.user_id == attendee_user.id
    assert row.type == NotificationType.MENTION

    # Inactive user -> skipped cleanly
    res_inactive = deliver_notification_task.delay(
        user_id=str(deactivated_user.id),
        notification_type=NotificationType.MENTION.value,
        title="Skip me",
        body="Should not persist.",
    )
    assert res_inactive.get() is None

    # Nonexistent user -> skipped cleanly
    res_missing = deliver_notification_task.delay(
        user_id=str(uuid.uuid4()),
        notification_type=NotificationType.MENTION.value,
        title="Missing",
        body="Should not persist.",
    )
    assert res_missing.get() is None


@pytest.mark.asyncio
async def test_smtp_helper_and_resilience_on_smtp_failure(
    db_session: AsyncSession,
    attendee_user: User,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """SMTP sends when enabled and failures do not abort DB notification delivery."""
    sent_messages: list[str] = []

    class FakeSMTP:
        def __init__(self, host: str, port: int, timeout: int = 5) -> None:
            self.host = host
            self.port = port

        def __enter__(self) -> Self:
            return self

        def __exit__(self, *_args: object) -> None:
            return None

        def login(self, user: str, password: str) -> None:
            return None

        def send_message(self, msg: Any) -> None:
            sent_messages.append(msg["To"])

    monkeypatch.setattr(settings, "SMTP_ENABLED", True)
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)

    ok = send_email_notification(
        to_email=attendee_user.email,
        subject="Hello",
        body="Body",
    )
    assert ok is True
    assert sent_messages == [attendee_user.email]

    # Now make SMTP fail; deliver_notification_task still persists DB notification.
    def failing_smtp(*_args: Any, **_kwargs: Any) -> Any:
        raise OSError("SMTP server unavailable")

    monkeypatch.setattr(smtplib, "SMTP", failing_smtp)
    res = deliver_notification_task.delay(
        user_id=str(attendee_user.id),
        notification_type=NotificationType.BOOKING_CONFIRMED.value,
        title="Still Saved",
        body="DB row must survive SMTP failure.",
    )
    notif_id = res.get()
    assert notif_id is not None
    saved = (
        await db_session.execute(select(Notification).where(Notification.id == uuid.UUID(notif_id)))
    ).scalar_one_or_none()
    assert saved is not None


# ---------------------------------------------------------------------------
# Notification API endpoint tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_notifications_endpoints_pagination_filters_and_read_toggles(
    client: AsyncClient,
    db_session: AsyncSession,
    attendee_user: User,
    second_attendee: User,
) -> None:
    """List, type/read filters, pagination, unread-count, mark read/unread, and mark all read."""
    # Unauthenticated -> 401
    assert (await client.get("/api/v1/notifications")).status_code == 401
    assert (await client.get("/api/v1/notifications/unread-count")).status_code == 401

    # Seed notifications for attendee_user (with staggered timestamps) and second_attendee.
    base_time = datetime.now(UTC) - timedelta(minutes=10)
    n1 = await notification_service.create_notification(
        db_session,
        user_id=attendee_user.id,
        notification_type=NotificationType.BOOKING_CONFIRMED,
        title="First",
        body="Booking 1",
    )
    n1.created_at = base_time
    n2 = await notification_service.create_notification(
        db_session,
        user_id=attendee_user.id,
        notification_type=NotificationType.MENTION,
        title="Second",
        body="Mention 1",
    )
    n2.created_at = base_time + timedelta(minutes=1)
    n3 = await notification_service.create_notification(
        db_session,
        user_id=attendee_user.id,
        notification_type=NotificationType.NEW_REVIEW,
        title="Third",
        body="Review 1",
    )
    n3.created_at = base_time + timedelta(minutes=2)

    other_notif = await notification_service.create_notification(
        db_session,
        user_id=second_attendee.id,
        notification_type=NotificationType.EVENT_CANCELLED,
        title="Other User",
        body="Should be isolated",
    )
    await db_session.commit()

    # Unread count == 3 for attendee_user
    count_resp = await client.get(
        "/api/v1/notifications/unread-count",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
    )
    assert count_resp.status_code == 200
    assert count_resp.json()["unread_count"] == 3

    # Pagination & newest-first order
    page1 = await client.get(
        "/api/v1/notifications?page=1&size=2",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
    )
    assert page1.status_code == 200
    body1 = page1.json()
    assert body1["total"] == 3
    assert [item["id"] for item in body1["items"]] == [str(n3.id), str(n2.id)]

    # Type filter
    mention_only = await client.get(
        "/api/v1/notifications?type=mention",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
    )
    assert mention_only.status_code == 200
    assert mention_only.json()["total"] == 1
    assert mention_only.json()["items"][0]["id"] == str(n2.id)

    # Mark n2 read -> 200, unread count drops to 2
    read_resp = await client.patch(
        f"/api/v1/notifications/{n2.id}/read",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
    )
    assert read_resp.status_code == 200
    assert read_resp.json()["is_read"] is True
    assert (
        await client.get(
            "/api/v1/notifications/unread-count",
            headers=attendee_user.headers,  # type: ignore[attr-defined]
        )
    ).json()["unread_count"] == 2

    # Filter by is_read=true
    read_filtered = await client.get(
        "/api/v1/notifications?is_read=true",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
    )
    assert read_filtered.status_code == 200
    assert read_filtered.json()["total"] == 1
    assert read_filtered.json()["items"][0]["id"] == str(n2.id)

    # Mark n2 unread -> 200, unread count returns to 3
    unread_resp = await client.patch(
        f"/api/v1/notifications/{n2.id}/unread",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
    )
    assert unread_resp.status_code == 200
    assert unread_resp.json()["is_read"] is False
    assert (
        await client.get(
            "/api/v1/notifications/unread-count",
            headers=attendee_user.headers,  # type: ignore[attr-defined]
        )
    ).json()["unread_count"] == 3

    # IDOR & 404 protection
    assert (
        await client.patch(
            f"/api/v1/notifications/{other_notif.id}/read",
            headers=attendee_user.headers,  # type: ignore[attr-defined]
        )
    ).status_code == 403
    assert (
        await client.patch(
            f"/api/v1/notifications/{uuid.uuid4()}/read",
            headers=attendee_user.headers,  # type: ignore[attr-defined]
        )
    ).status_code == 404

    # Mark all read -> updated_count == 3, other user untouched
    read_all = await client.patch(
        "/api/v1/notifications/read-all",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
    )
    assert read_all.status_code == 200
    assert read_all.json()["updated_count"] == 3

    assert (
        await client.get(
            "/api/v1/notifications/unread-count",
            headers=attendee_user.headers,  # type: ignore[attr-defined]
        )
    ).json()["unread_count"] == 0
    assert (
        await client.get(
            "/api/v1/notifications/unread-count",
            headers=second_attendee.headers,  # type: ignore[attr-defined]
        )
    ).json()["unread_count"] == 1


# ---------------------------------------------------------------------------
# End-to-end post-commit wiring (booking, event cancel, reviews)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_booking_creates_notification_and_rollback_sends_nothing(
    client: AsyncClient,
    db_session: AsyncSession,
    attendee_user: User,
    make_notif_event: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Booking creation triggers booking_confirmed after commit; rollback produces zero notifications."""
    event = await make_notif_event(title="PyCon Live", total_tickets=10)

    resp = await client.post(
        f"/api/v1/events/{event.id}/bookings",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
        json={"quantity": 2},
    )
    assert resp.status_code == 201
    booking_id = resp.json()["id"]

    notifs = list(
        (
            await db_session.execute(
                select(Notification).where(
                    Notification.user_id == attendee_user.id,
                    Notification.type == NotificationType.BOOKING_CONFIRMED,
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(notifs) == 1
    assert notifs[0].data["booking_id"] == booking_id
    assert notifs[0].data["event_id"] == str(event.id)
    assert notifs[0].data["quantity"] == 2

    # Mid-transaction failure must NOT dispatch Celery notifications
    attendee_id = attendee_user.id

    def exploding_audit(*_args: Any, **_kwargs: Any) -> None:
        raise RuntimeError("Simulated mid-tx failure")

    monkeypatch.setattr(booking_service, "_audit", exploding_audit)
    with pytest.raises(RuntimeError, match="Simulated mid-tx failure"):
        await booking_service.create_booking(
            db_session,
            event_id=event.id,
            current_user=attendee_user,
            payload=BookingCreate(quantity=1),
        )

    count_after = int(
        (
            await db_session.execute(
                select(func.count(Notification.id)).where(Notification.user_id == attendee_id)
            )
        ).scalar_one()
    )
    assert count_after == 1


@pytest.mark.asyncio
async def test_event_cancelled_notifies_all_active_booked_users_once_after_commit(
    client: AsyncClient,
    db_session: AsyncSession,
    attendee_user: User,
    second_attendee: User,
    organizer_user: User,
    make_notif_event: Any,
) -> None:
    """Cancelling an event notifies each distinct active ticket holder once, skips cancelled bookings."""
    event = await make_notif_event(title="Cancelled Concert", total_tickets=20)

    # attendee_user makes 2 confirmed bookings; second_attendee makes 1 and cancels it.
    b1 = await client.post(
        f"/api/v1/events/{event.id}/bookings",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
        json={"quantity": 1},
    )
    b2 = await client.post(
        f"/api/v1/events/{event.id}/bookings",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
        json={"quantity": 2},
    )
    b3 = await client.post(
        f"/api/v1/events/{event.id}/bookings",
        headers=second_attendee.headers,  # type: ignore[attr-defined]
        json={"quantity": 1},
    )
    assert b1.status_code == 201 and b2.status_code == 201 and b3.status_code == 201

    cancel_b3 = await client.delete(
        f"/api/v1/bookings/{b3.json()['id']}",
        headers=second_attendee.headers,  # type: ignore[attr-defined]
    )
    assert cancel_b3.status_code == 200

    # Cancel event
    cancel_event = await client.patch(
        f"/api/v1/events/{event.id}",
        headers=organizer_user.headers,  # type: ignore[attr-defined]
        json={"status": EventStatus.CANCELLED.value},
    )
    assert cancel_event.status_code == 200

    # attendee_user gets 1 event_cancelled notification; second_attendee gets 0
    att1_cancelled = list(
        (
            await db_session.execute(
                select(Notification).where(
                    Notification.user_id == attendee_user.id,
                    Notification.type == NotificationType.EVENT_CANCELLED,
                )
            )
        )
        .scalars()
        .all()
    )
    att2_cancelled = list(
        (
            await db_session.execute(
                select(Notification).where(
                    Notification.user_id == second_attendee.id,
                    Notification.type == NotificationType.EVENT_CANCELLED,
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(att1_cancelled) == 1
    assert att1_cancelled[0].data["event_id"] == str(event.id)
    assert len(att2_cancelled) == 0

    # Idempotent repeat PATCH status=cancelled does not duplicate notifications
    repeat_cancel = await client.patch(
        f"/api/v1/events/{event.id}",
        headers=organizer_user.headers,  # type: ignore[attr-defined]
        json={"status": EventStatus.CANCELLED.value},
    )
    assert repeat_cancel.status_code == 200
    att1_after_repeat = list(
        (
            await db_session.execute(
                select(Notification).where(
                    Notification.user_id == attendee_user.id,
                    Notification.type == NotificationType.EVENT_CANCELLED,
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(att1_after_repeat) == 1


@pytest.mark.asyncio
async def test_event_update_failure_does_not_dispatch_cancel_notifications(
    db_session: AsyncSession,
    attendee_user: User,
    organizer_user: User,
    make_notif_event: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """If an event cancellation transaction fails before commit, zero notifications are sent."""
    from app.events import service as event_service

    event = await make_notif_event(title="Rollback Cancel Event", total_tickets=10)
    await booking_service.create_booking(
        db_session,
        event_id=event.id,
        current_user=attendee_user,
        payload=BookingCreate(quantity=1),
    )

    def exploding_audit(*_args: Any, **_kwargs: Any) -> None:
        raise RuntimeError("Simulated event cancel failure")

    monkeypatch.setattr(event_service, "_audit", exploding_audit)
    with pytest.raises(RuntimeError, match="Simulated event cancel failure"):
        await event_service.update_event(
            db_session,
            event,
            EventUpdate(status=EventStatus.CANCELLED),
            actor_id=organizer_user.id,
        )

    cancelled_notifs = list(
        (
            await db_session.execute(
                select(Notification).where(
                    Notification.user_id == attendee_user.id,
                    Notification.type == NotificationType.EVENT_CANCELLED,
                )
            )
        )
        .scalars()
        .all()
    )
    assert cancelled_notifs == []


@pytest.mark.asyncio
async def test_reviews_and_mentions_dispatch_notifications_after_commit(
    client: AsyncClient,
    db_session: AsyncSession,
    attendee_user: User,
    second_attendee: User,
    organizer_user: User,
    make_notif_event: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Reviews notify organizer (new_review) and @mentioned users (mention); edits notify only new mentions."""
    event = await make_notif_event(title="Workshop Day 4", total_tickets=20)
    await client.post(
        f"/api/v1/events/{event.id}/bookings",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
        json={"quantity": 1},
    )

    second_local = second_attendee.email.split("@")[0]
    self_local = attendee_user.email.split("@")[0]

    # Create review mentioning second_attendee and self
    review_resp = await client.post(
        f"/api/v1/events/{event.id}/reviews",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
        json={
            "rating": 5,
            "comment": f"Great workshop! Shoutout @{second_local} and @{self_local}.",
        },
    )
    assert review_resp.status_code == 201
    review_id = review_resp.json()["id"]

    # Organizer received new_review
    org_notifs = list(
        (
            await db_session.execute(
                select(Notification).where(
                    Notification.user_id == organizer_user.id,
                    Notification.type == NotificationType.NEW_REVIEW,
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(org_notifs) == 1
    assert org_notifs[0].data["review_id"] == review_id

    # second_attendee received 1 mention; self-mention produced none
    second_mentions = list(
        (
            await db_session.execute(
                select(Notification).where(
                    Notification.user_id == second_attendee.id,
                    Notification.type == NotificationType.MENTION,
                )
            )
        )
        .scalars()
        .all()
    )
    self_mentions = list(
        (
            await db_session.execute(
                select(Notification).where(
                    Notification.user_id == attendee_user.id,
                    Notification.type == NotificationType.MENTION,
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(second_mentions) == 1
    assert len(self_mentions) == 0

    # Organizer replies and mentions attendee_user -> attendee_user receives 1 mention
    reply_resp = await client.post(
        f"/api/v1/reviews/{review_id}/replies",
        headers=organizer_user.headers,  # type: ignore[attr-defined]
        json={"comment": f"Thanks @{self_local} for attending!"},
    )
    assert reply_resp.status_code == 201

    self_mentions_after_reply = list(
        (
            await db_session.execute(
                select(Notification).where(
                    Notification.user_id == attendee_user.id,
                    Notification.type == NotificationType.MENTION,
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(self_mentions_after_reply) == 1

    # Editing review while keeping @{second_local} and adding @{org_local} notifies ONLY organizer
    org_local = organizer_user.email.split("@")[0]
    edit_resp = await client.patch(
        f"/api/v1/reviews/{review_id}",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
        json={
            "comment": f"Updated: thanks @{second_local} and @{org_local}!",
        },
    )
    assert edit_resp.status_code == 200

    second_mentions_after_edit = list(
        (
            await db_session.execute(
                select(Notification).where(
                    Notification.user_id == second_attendee.id,
                    Notification.type == NotificationType.MENTION,
                )
            )
        )
        .scalars()
        .all()
    )
    org_mentions_after_edit = list(
        (
            await db_session.execute(
                select(Notification).where(
                    Notification.user_id == organizer_user.id,
                    Notification.type == NotificationType.MENTION,
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(second_mentions_after_edit) == 1
    assert len(org_mentions_after_edit) == 1

    # Mid-transaction review failure must dispatch zero notifications
    await client.delete(
        f"/api/v1/reviews/{review_id}",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
    )

    def exploding_review_audit(*_args: Any, **_kwargs: Any) -> None:
        raise RuntimeError("Simulated review failure")

    monkeypatch.setattr(review_service, "_audit", exploding_review_audit)
    with pytest.raises(RuntimeError, match="Simulated review failure"):
        await review_service.create_review(
            db_session,
            event_id=event.id,
            current_user=attendee_user,
            payload=ReviewCreate(
                rating=5,
                comment=f"Should fail @{second_local}",
            ),
        )

    # Counts unchanged after rollback
    org_notifs_after = list(
        (
            await db_session.execute(
                select(Notification).where(
                    Notification.user_id == organizer_user.id,
                    Notification.type == NotificationType.NEW_REVIEW,
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(org_notifs_after) == 1
    assert inspect.iscoroutinefunction(notification_service.create_notification)


@pytest.mark.asyncio
async def test_notifications_deactivated_user_admin_idor_and_invalid_type(
    client: AsyncClient,
    db_session: AsyncSession,
    attendee_user: User,
    admin_user: User,
    deactivated_user: User,
) -> None:
    """Deactivated users get 401; admin cannot toggle another user's notification; invalid type -> 422."""
    notif = await notification_service.create_notification(
        db_session,
        user_id=attendee_user.id,
        notification_type=NotificationType.BOOKING_CONFIRMED,
        title="Personal",
        body="Only owner can mark read.",
    )

    # Deactivated user rejected on all endpoints -> 401
    for method, url in (
        ("GET", "/api/v1/notifications"),
        ("GET", "/api/v1/notifications/unread-count"),
        ("PATCH", "/api/v1/notifications/read-all"),
        ("PATCH", f"/api/v1/notifications/{notif.id}/read"),
        ("PATCH", f"/api/v1/notifications/{notif.id}/unread"),
    ):
        resp = await client.request(
            method,
            url,
            headers=deactivated_user.headers,  # type: ignore[attr-defined]
        )
        assert resp.status_code == 401

    # Admin cannot mark another user's notification read or unread -> 403
    assert (
        await client.patch(
            f"/api/v1/notifications/{notif.id}/read",
            headers=admin_user.headers,  # type: ignore[attr-defined]
        )
    ).status_code == 403
    assert (
        await client.patch(
            f"/api/v1/notifications/{notif.id}/unread",
            headers=admin_user.headers,  # type: ignore[attr-defined]
        )
    ).status_code == 403

    # Invalid type query filter -> 422
    bad_type = await client.get(
        "/api/v1/notifications?type=nonexistent_type",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
    )
    assert bad_type.status_code == 422

    # Mark all read twice: second call is an idempotent no-op with updated_count == 0
    first_all = await client.patch(
        "/api/v1/notifications/read-all",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
    )
    assert first_all.status_code == 200
    assert first_all.json()["updated_count"] == 1

    second_all = await client.patch(
        "/api/v1/notifications/read-all",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
    )
    assert second_all.status_code == 200
    assert second_all.json()["updated_count"] == 0


@pytest.mark.asyncio
async def test_event_cancelled_skips_soft_deleted_bookings_and_deactivated_users(
    client: AsyncClient,
    db_session: AsyncSession,
    attendee_user: User,
    second_attendee: User,
    deactivated_user: User,
    organizer_user: User,
    make_notif_event: Any,
) -> None:
    """Event cancellation notifies active ticket holders only, skipping deleted bookings & inactive users."""
    event = await make_notif_event(title="Selective Cancel Event", total_tickets=20)

    # attendee_user: active confirmed booking (SHOULD be notified)
    active_booking = Booking(
        user_id=attendee_user.id,
        event_id=event.id,
        quantity=1,
        total_price=event.price,
        status=BookingStatus.CONFIRMED,
    )
    # second_attendee: soft-deleted confirmed booking (should NOT be notified)
    deleted_booking = Booking(
        user_id=second_attendee.id,
        event_id=event.id,
        quantity=1,
        total_price=event.price,
        status=BookingStatus.CONFIRMED,
        deleted_at=datetime.now(UTC),
    )
    # deactivated_user: confirmed booking for inactive user (should NOT be notified)
    inactive_booking = Booking(
        user_id=deactivated_user.id,
        event_id=event.id,
        quantity=1,
        total_price=event.price,
        status=BookingStatus.CONFIRMED,
    )
    db_session.add_all([active_booking, deleted_booking, inactive_booking])
    await db_session.commit()

    cancel_resp = await client.patch(
        f"/api/v1/events/{event.id}",
        headers=organizer_user.headers,  # type: ignore[attr-defined]
        json={"status": EventStatus.CANCELLED.value},
    )
    assert cancel_resp.status_code == 200

    for uid, expected in (
        (attendee_user.id, 1),
        (second_attendee.id, 0),
        (deactivated_user.id, 0),
    ):
        count = int(
            (
                await db_session.execute(
                    select(func.count(Notification.id)).where(
                        Notification.user_id == uid,
                        Notification.type == NotificationType.EVENT_CANCELLED,
                    )
                )
            ).scalar_one()
        )
        assert count == expected


@pytest.mark.asyncio
async def test_organizer_self_review_and_mention_alias_edit_no_duplicate_notifications(
    client: AsyncClient,
    db_session: AsyncSession,
    organizer_user: User,
    second_attendee: User,
    make_notif_event: Any,
) -> None:
    """Organizer reviewing own event sends no new_review to self; alias edit sends no duplicate mention."""
    event = await make_notif_event(title="Alias Mention Event", total_tickets=20)

    # Organizer books and reviews own event mentioning second_attendee by @handle
    book_resp = await client.post(
        f"/api/v1/events/{event.id}/bookings",
        headers=organizer_user.headers,  # type: ignore[attr-defined]
        json={"quantity": 1},
    )
    assert book_resp.status_code == 201

    other_local = second_attendee.email.split("@")[0]
    rev_resp = await client.post(
        f"/api/v1/events/{event.id}/reviews",
        headers=organizer_user.headers,  # type: ignore[attr-defined]
        json={"rating": 5, "comment": f"Thanks @{other_local} for joining!"},
    )
    assert rev_resp.status_code == 201
    review_id = rev_resp.json()["id"]

    # Organizer should NOT get a new_review notification for reviewing own event
    org_new_reviews = int(
        (
            await db_session.execute(
                select(func.count(Notification.id)).where(
                    Notification.user_id == organizer_user.id,
                    Notification.type == NotificationType.NEW_REVIEW,
                )
            )
        ).scalar_one()
    )
    assert org_new_reviews == 0

    # Edit comment replacing @handle with @full_email for the SAME user -> no duplicate mention!
    edit_resp = await client.patch(
        f"/api/v1/reviews/{review_id}",
        headers=organizer_user.headers,  # type: ignore[attr-defined]
        json={"comment": f"Thanks @{second_attendee.email} for joining!"},
    )
    assert edit_resp.status_code == 200

    mention_count = int(
        (
            await db_session.execute(
                select(func.count(Notification.id)).where(
                    Notification.user_id == second_attendee.id,
                    Notification.type == NotificationType.MENTION,
                )
            )
        ).scalar_one()
    )
    assert mention_count == 1


@pytest.mark.asyncio
async def test_reply_notifies_parent_author_and_dedupe_prevents_duplicates(
    client: AsyncClient,
    db_session: AsyncSession,
    attendee_user: User,
    organizer_user: User,
    make_notif_event: Any,
) -> None:
    """Replying without @mention notifies review author; duplicate dedupe_key skips duplicates."""
    event = await make_notif_event(title="Reply Notify Event", total_tickets=10)
    book_resp = await client.post(
        f"/api/v1/events/{event.id}/bookings",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
        json={"quantity": 1},
    )
    assert book_resp.status_code == 201
    booking_id = book_resp.json()["id"]

    rev_resp = await client.post(
        f"/api/v1/events/{event.id}/reviews",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
        json={"rating": 5, "comment": "Loved it!"},
    )
    assert rev_resp.status_code == 201
    review_id = rev_resp.json()["id"]

    reply_resp = await client.post(
        f"/api/v1/reviews/{review_id}/replies",
        headers=organizer_user.headers,  # type: ignore[attr-defined]
        json={"comment": "Thank you for coming!"},
    )
    assert reply_resp.status_code == 201

    author_notifs = list(
        (
            await db_session.execute(
                select(Notification).where(
                    Notification.user_id == attendee_user.id,
                    Notification.type == NotificationType.NEW_REVIEW,
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(author_notifs) == 1
    assert author_notifs[0].data["parent_review_id"] == review_id

    # Cancelling booking dispatches booking_cancellation notification
    cancel_resp = await client.delete(
        f"/api/v1/bookings/{booking_id}",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
    )
    assert cancel_resp.status_code == 200
    cancel_notifs = list(
        (
            await db_session.execute(
                select(Notification).where(
                    Notification.user_id == attendee_user.id,
                    Notification.type == NotificationType.BOOKING_CANCELLATION,
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(cancel_notifs) == 1

    # Retrying deliver_notification_task with the same dedupe_key is a no-op
    dup = deliver_notification_task.delay(
        user_id=str(attendee_user.id),
        notification_type=NotificationType.BOOKING_CANCELLATION.value,
        title="Duplicate",
        body="Should be deduplicated",
        data={"dedupe_key": f"booking_cancellation:{booking_id}"},
    )
    assert dup.get() is None

    after_count = int(
        (
            await db_session.execute(
                select(func.count(Notification.id)).where(
                    Notification.user_id == attendee_user.id,
                    Notification.type == NotificationType.BOOKING_CANCELLATION,
                )
            )
        ).scalar_one()
    )
    assert after_count == 1


@pytest.mark.asyncio
async def test_maintenance_tasks_complete_events_and_reminders(
    db_session: AsyncSession,
    attendee_user: User,
    make_notif_event: Any,
) -> None:
    """Maintenance helpers auto-complete finished events and find 24h reminder targets."""
    finished = await make_notif_event(title="Finished Show", total_tickets=10)
    finished.starts_at = datetime.now(UTC) - timedelta(hours=6)

    upcoming = await make_notif_event(title="Tomorrow Show", total_tickets=10)
    upcoming.starts_at = datetime.now(UTC) + timedelta(hours=6)

    booking = Booking(
        user_id=attendee_user.id,
        event_id=upcoming.id,
        quantity=1,
        total_price=upcoming.price,
        status=BookingStatus.CONFIRMED,
    )
    db_session.add(booking)
    await db_session.commit()

    targets = await collect_upcoming_reminder_targets()
    assert (str(attendee_user.id), str(upcoming.id), "Tomorrow Show") in targets

    completed_count = await complete_finished_events(grace_hours=4)
    assert completed_count >= 1
    await db_session.refresh(finished)
    assert finished.status == EventStatus.COMPLETED
