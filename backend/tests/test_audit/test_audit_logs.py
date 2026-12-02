import uuid
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

import pytest
from httpx import AsyncClient
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit import AuditLog
from app.models.booking import Booking, BookingStatus
from app.models.event import Event, EventStatus
from app.models.review import Review
from app.models.user import User, UserRole


@pytest.mark.asyncio
async def test_audit_logs_rbac_matrix(
    client: AsyncClient,
    admin_user: User,
    organizer_user: User,
    attendee_user: User,
    deactivated_user: User,
) -> None:
    """Only active admins can query GET /audit-logs."""
    unauth = await client.get("/api/v1/audit-logs")
    assert unauth.status_code == 401

    deact = await client.get(
        "/api/v1/audit-logs",
        headers=deactivated_user.headers,  # type: ignore[attr-defined]
    )
    assert deact.status_code == 401

    att = await client.get(
        "/api/v1/audit-logs",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
    )
    assert att.status_code == 403

    org = await client.get(
        "/api/v1/audit-logs",
        headers=organizer_user.headers,  # type: ignore[attr-defined]
    )
    assert org.status_code == 403

    adm = await client.get(
        "/api/v1/audit-logs",
        headers=admin_user.headers,  # type: ignore[attr-defined]
    )
    assert adm.status_code == 200
    body = adm.json()
    assert set(body.keys()) == {"items", "total", "page", "size"}


@pytest.mark.asyncio
async def test_audit_logs_end_to_end_critical_actions_and_filters(
    client: AsyncClient,
    db_session: AsyncSession,
    admin_user: User,
    organizer_user: User,
    attendee_user: User,
) -> None:
    """Verify audit entries for event create/cancel, role change, booking create/cancel & filters."""
    created_event_id: uuid.UUID | None = None
    created_booking_id: uuid.UUID | None = None
    attendee_id = attendee_user.id

    try:
        # 1. Event create -> EVENT_CREATE
        ev_resp = await client.post(
            "/api/v1/events",
            headers=organizer_user.headers,  # type: ignore[attr-defined]
            json={
                "title": f"Audit Event {uuid.uuid4().hex[:6]}",
                "description": "Audit test event",
                "venue": "Main Hall",
                "starts_at": (datetime.now(UTC) + timedelta(days=10)).isoformat(),
                "price": "25.00",
                "total_tickets": 15,
                "status": "published",
                "tag_ids": [],
            },
        )
        assert ev_resp.status_code == 201
        created_event_id = uuid.UUID(ev_resp.json()["id"])

        # 2. Booking create -> BOOKING_CREATE
        bk_resp = await client.post(
            f"/api/v1/events/{created_event_id}/bookings",
            headers=attendee_user.headers,  # type: ignore[attr-defined]
            json={"quantity": 2},
        )
        assert bk_resp.status_code == 201
        created_booking_id = uuid.UUID(bk_resp.json()["id"])

        # 3. Booking cancel -> BOOKING_CANCEL
        bk_cancel_resp = await client.delete(
            f"/api/v1/bookings/{created_booking_id}",
            headers=attendee_user.headers,  # type: ignore[attr-defined]
        )
        assert bk_cancel_resp.status_code == 200

        # 4. Event cancel -> EVENT_CANCEL
        ev_cancel_resp = await client.patch(
            f"/api/v1/events/{created_event_id}",
            headers=organizer_user.headers,  # type: ignore[attr-defined]
            json={"status": "cancelled"},
        )
        assert ev_cancel_resp.status_code == 200

        # 5. Role change -> ADMIN_UPDATE_USER
        role_resp = await client.patch(
            f"/api/v1/admin/users/{attendee_user.id}",
            headers=admin_user.headers,  # type: ignore[attr-defined]
            json={"role": UserRole.ORGANIZER.value},
        )
        assert role_resp.status_code == 200

        # Filter by actor_id=organizer_user.id
        org_logs = await client.get(
            f"/api/v1/audit-logs?actor_id={organizer_user.id}&size=50",
            headers=admin_user.headers,  # type: ignore[attr-defined]
        )
        assert org_logs.status_code == 200
        org_actions = {(item["action"], item["entity_id"]) for item in org_logs.json()["items"]}
        assert ("EVENT_CREATE", str(created_event_id)) in org_actions
        assert ("EVENT_CANCEL", str(created_event_id)) in org_actions

        # Filter by action (case-insensitive) for booking create & cancel
        book_create_logs = await client.get(
            f"/api/v1/audit-logs?actor_id={attendee_user.id}&action=booking_create",
            headers=admin_user.headers,  # type: ignore[attr-defined]
        )
        assert book_create_logs.status_code == 200
        assert any(
            item["entity_id"] == str(created_booking_id)
            for item in book_create_logs.json()["items"]
        )

        book_cancel_logs = await client.get(
            f"/api/v1/audit-logs?actor_id={attendee_user.id}&action=BOOKING_CANCEL",
            headers=admin_user.headers,  # type: ignore[attr-defined]
        )
        assert book_cancel_logs.status_code == 200
        assert any(
            item["entity_id"] == str(created_booking_id)
            for item in book_cancel_logs.json()["items"]
        )

        # Filter by entity_type=User & action=ADMIN_UPDATE_USER for role change
        role_logs = await client.get(
            f"/api/v1/audit-logs?actor_id={admin_user.id}&entity_type=User&action=ADMIN_UPDATE_USER",
            headers=admin_user.headers,  # type: ignore[attr-defined]
        )
        assert role_logs.status_code == 200
        matching_role = [
            item for item in role_logs.json()["items"] if item["entity_id"] == str(attendee_user.id)
        ]
        assert len(matching_role) == 1
        assert matching_role[0]["metadata"]["previous_role"] == UserRole.ATTENDEE.value
        assert matching_role[0]["metadata"]["new_role"] == UserRole.ORGANIZER.value
        assert matching_role[0]["actor"]["email"] == admin_user.email

        # Pagination check
        page1 = await client.get(
            f"/api/v1/audit-logs?actor_id={organizer_user.id}&page=1&size=1",
            headers=admin_user.headers,  # type: ignore[attr-defined]
        )
        page2 = await client.get(
            f"/api/v1/audit-logs?actor_id={organizer_user.id}&page=2&size=1",
            headers=admin_user.headers,  # type: ignore[attr-defined]
        )
        assert page1.status_code == 200 and page2.status_code == 200
        assert page1.json()["total"] >= 2
        assert len(page1.json()["items"]) == 1
        assert page1.json()["items"][0]["id"] != page2.json()["items"][0]["id"]

        # Date range filter check (future range returns 0; valid range includes items; invalid range -> 422)
        now = datetime.now(UTC)
        future_qs = urlencode({"date_from": (now + timedelta(hours=1)).isoformat()})
        future_resp = await client.get(
            f"/api/v1/audit-logs?{future_qs}",
            headers=admin_user.headers,  # type: ignore[attr-defined]
        )
        assert future_resp.status_code == 200
        assert future_resp.json()["total"] == 0

        valid_qs = urlencode(
            {
                "actor_id": str(organizer_user.id),
                "date_from": (now - timedelta(minutes=5)).isoformat(),
                "date_to": (now + timedelta(minutes=5)).isoformat(),
            }
        )
        valid_resp = await client.get(
            f"/api/v1/audit-logs?{valid_qs}",
            headers=admin_user.headers,  # type: ignore[attr-defined]
        )
        assert valid_resp.status_code == 200
        assert valid_resp.json()["total"] >= 2

        invalid_qs = urlencode(
            {
                "date_from": (now + timedelta(days=1)).isoformat(),
                "date_to": now.isoformat(),
            }
        )
        invalid_resp = await client.get(
            f"/api/v1/audit-logs?{invalid_qs}",
            headers=admin_user.headers,  # type: ignore[attr-defined]
        )
        assert invalid_resp.status_code == 422
    finally:
        await db_session.rollback()
        if created_booking_id is not None:
            await db_session.execute(
                delete(AuditLog).where(
                    AuditLog.entity_type == "Booking",
                    AuditLog.entity_id == created_booking_id,
                )
            )
            await db_session.execute(delete(Booking).where(Booking.id == created_booking_id))
        if created_event_id is not None:
            await db_session.execute(
                delete(AuditLog).where(
                    AuditLog.entity_type == "Event",
                    AuditLog.entity_id == created_event_id,
                )
            )
            await db_session.execute(delete(Event).where(Event.id == created_event_id))
        await db_session.execute(
            delete(AuditLog).where(
                AuditLog.entity_type == "User",
                AuditLog.entity_id == attendee_id,
            )
        )
        await db_session.commit()


@pytest.mark.asyncio
async def test_audit_logs_review_lifecycle_system_actor_and_empty_filters(
    client: AsyncClient,
    db_session: AsyncSession,
    admin_user: User,
    organizer_user: User,
    attendee_user: User,
) -> None:
    """Review audit entries, null-actor system logs, and empty-result filters work cleanly."""
    event = Event(
        organizer_id=organizer_user.id,
        title=f"Audit Review Event {uuid.uuid4().hex[:6]}",
        description="Event for review audit verification",
        venue="Hall",
        starts_at=datetime.now(UTC) + timedelta(days=5),
        price=10,
        total_tickets=20,
        tickets_available=20,
        status=EventStatus.PUBLISHED,
    )
    db_session.add(event)
    await db_session.flush()
    event_id = event.id

    booking = Booking(
        user_id=attendee_user.id,
        event_id=event_id,
        quantity=1,
        total_price=10,
        status=BookingStatus.CONFIRMED,
    )
    system_log = AuditLog(
        actor_id=None,
        action="SYSTEM_CLEANUP",
        entity_type="System",
        entity_id=uuid.uuid4(),
        metadata_json={"source": "scheduler"},
    )
    db_session.add_all([booking, system_log])
    await db_session.commit()
    system_log_id = system_log.id

    created_review_ids: list[uuid.UUID] = []
    try:
        # Create review, reply, update, delete
        rev = await client.post(
            f"/api/v1/events/{event_id}/reviews",
            headers=attendee_user.headers,  # type: ignore[attr-defined]
            json={"rating": 4, "comment": "Nice!"},
        )
        assert rev.status_code == 201
        rev_id = uuid.UUID(rev.json()["id"])
        created_review_ids.append(rev_id)

        rep = await client.post(
            f"/api/v1/reviews/{rev_id}/replies",
            headers=organizer_user.headers,  # type: ignore[attr-defined]
            json={"comment": "Thanks!"},
        )
        assert rep.status_code == 201
        created_review_ids.append(uuid.UUID(rep.json()["id"]))

        upd = await client.patch(
            f"/api/v1/reviews/{rev_id}",
            headers=attendee_user.headers,  # type: ignore[attr-defined]
            json={"rating": 5, "comment": "Even better!"},
        )
        assert upd.status_code == 200

        dl = await client.delete(
            f"/api/v1/reviews/{rev_id}",
            headers=attendee_user.headers,  # type: ignore[attr-defined]
        )
        assert dl.status_code == 204

        review_logs = await client.get(
            "/api/v1/audit-logs?entity_type=review&size=50",
            headers=admin_user.headers,  # type: ignore[attr-defined]
        )
        assert review_logs.status_code == 200
        seen_actions = {
            item["action"]
            for item in review_logs.json()["items"]
            if uuid.UUID(item["entity_id"]) in created_review_ids
        }
        assert seen_actions == {
            "REVIEW_CREATE",
            "REVIEW_REPLY_CREATE",
            "REVIEW_UPDATE",
            "REVIEW_DELETE",
        }

        # System/null-actor log serializes with actor=None
        sys_logs = await client.get(
            "/api/v1/audit-logs?action=SYSTEM_CLEANUP",
            headers=admin_user.headers,  # type: ignore[attr-defined]
        )
        assert sys_logs.status_code == 200
        matched = [item for item in sys_logs.json()["items"] if item["id"] == str(system_log_id)]
        assert len(matched) == 1
        assert matched[0]["actor_id"] is None
        assert matched[0]["actor"] is None
        assert matched[0]["metadata"] == {"source": "scheduler"}

        # Non-matching filter returns clean empty page
        empty_resp = await client.get(
            f"/api/v1/audit-logs?actor_id={uuid.uuid4()}",
            headers=admin_user.headers,  # type: ignore[attr-defined]
        )
        assert empty_resp.status_code == 200
        assert empty_resp.json()["items"] == []
        assert empty_resp.json()["total"] == 0
    finally:
        await db_session.rollback()
        if created_review_ids:
            await db_session.execute(
                delete(AuditLog).where(
                    AuditLog.entity_type == "Review",
                    AuditLog.entity_id.in_(created_review_ids),
                )
            )
            await db_session.execute(
                delete(Review).where(
                    Review.event_id == event_id,
                    Review.parent_id.is_not(None),
                )
            )
            await db_session.execute(delete(Review).where(Review.event_id == event_id))
        await db_session.execute(delete(AuditLog).where(AuditLog.id == system_log_id))
        await db_session.execute(delete(Booking).where(Booking.event_id == event_id))
        await db_session.execute(delete(Event).where(Event.id == event_id))
        await db_session.commit()
