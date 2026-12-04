import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.bookings import hooks
from app.models.audit import AuditLog
from app.models.booking import Booking, BookingStatus
from app.models.event import EventStatus
from app.models.user import User


@pytest.mark.asyncio
async def test_create_booking_success_writes_audit_and_fires_post_commit_hooks(
    client: AsyncClient,
    db_session: AsyncSession,
    attendee_user: User,
    make_event: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Creating a booking decrements tickets, computes total_price, logs audit, and calls hooks."""
    event = await make_event(total_tickets=10, price=Decimal("25.50"))
    hook_calls: list[tuple[str, dict[str, Any]]] = []

    async def fake_confirmed(**kwargs: Any) -> None:
        hook_calls.append(("confirmed", kwargs))

    async def fake_availability(**kwargs: Any) -> None:
        hook_calls.append(("availability", kwargs))

    monkeypatch.setattr(hooks, "on_booking_confirmed", fake_confirmed)
    monkeypatch.setattr(hooks, "on_event_availability_changed", fake_availability)

    response = await client.post(
        f"/api/v1/events/{event.id}/bookings",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
        json={"quantity": 3},
    )
    assert response.status_code == 201
    data = response.json()
    assert data["user_id"] == str(attendee_user.id)
    assert data["event_id"] == str(event.id)
    assert data["quantity"] == 3
    assert data["total_price"] == "76.50"
    assert data["status"] == BookingStatus.CONFIRMED.value
    assert data["event"]["id"] == str(event.id)
    assert data["event"]["tickets_available"] == 7
    assert "deleted_at" not in data

    await db_session.refresh(event)
    assert event.tickets_available == 7

    audit_row = (
        await db_session.execute(
            select(AuditLog).where(
                AuditLog.entity_type == "Booking",
                AuditLog.entity_id == uuid.UUID(data["id"]),
                AuditLog.action == "BOOKING_CREATE",
            )
        )
    ).scalar_one()
    assert audit_row.actor_id == attendee_user.id
    assert audit_row.metadata_json["quantity"] == 3
    assert audit_row.metadata_json["tickets_available_after"] == 7

    assert [name for name, _ in hook_calls] == ["confirmed", "availability"]
    assert hook_calls[0][1]["quantity"] == 3
    assert hook_calls[1][1]["tickets_available"] == 7


@pytest.mark.asyncio
async def test_create_booking_requires_active_authentication(
    client: AsyncClient,
    deactivated_user: User,
    make_event: Any,
) -> None:
    """Unauthenticated and deactivated users receive 401."""
    event = await make_event(total_tickets=5)

    unauth = await client.post(f"/api/v1/events/{event.id}/bookings", json={"quantity": 1})
    assert unauth.status_code == 401

    deactivated = await client.post(
        f"/api/v1/events/{event.id}/bookings",
        headers=deactivated_user.headers,  # type: ignore[attr-defined]
        json={"quantity": 1},
    )
    assert deactivated.status_code == 401


@pytest.mark.parametrize(
    "bad_status",
    [EventStatus.DRAFT, EventStatus.CANCELLED, EventStatus.COMPLETED],
)
@pytest.mark.asyncio
async def test_create_booking_rejects_non_published_events(
    client: AsyncClient,
    attendee_user: User,
    make_event: Any,
    bad_status: EventStatus,
) -> None:
    """Only published events can be booked."""
    event = await make_event(status=bad_status, total_tickets=10)
    response = await client.post(
        f"/api/v1/events/{event.id}/bookings",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
        json={"quantity": 1},
    )
    assert response.status_code == 409
    assert "published" in response.json()["detail"].lower()


@pytest.mark.asyncio
async def test_create_booking_rejects_past_event(
    client: AsyncClient,
    attendee_user: User,
    make_event: Any,
) -> None:
    """Events whose starts_at is in the past cannot be booked."""
    event = await make_event(
        status=EventStatus.PUBLISHED,
        starts_at=datetime.now(UTC) - timedelta(hours=1),
        total_tickets=10,
    )
    response = await client.post(
        f"/api/v1/events/{event.id}/bookings",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
        json={"quantity": 1},
    )
    assert response.status_code == 409
    assert "already started" in response.json()["detail"].lower()


@pytest.mark.asyncio
async def test_create_booking_rejects_missing_or_soft_deleted_event(
    client: AsyncClient,
    attendee_user: User,
    make_event: Any,
) -> None:
    """Missing and soft-deleted events return 404."""
    missing_resp = await client.post(
        f"/api/v1/events/{uuid.uuid4()}/bookings",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
        json={"quantity": 1},
    )
    assert missing_resp.status_code == 404

    deleted_event = await make_event(deleted_at=datetime.now(UTC))
    deleted_resp = await client.post(
        f"/api/v1/events/{deleted_event.id}/bookings",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
        json={"quantity": 1},
    )
    assert deleted_resp.status_code == 404


@pytest.mark.asyncio
async def test_create_booking_sold_out_and_insufficient_tickets(
    client: AsyncClient,
    attendee_user: User,
    make_event: Any,
) -> None:
    """Sold-out and insufficient-ticket requests return 409 with clear messages."""
    sold_out = await make_event(total_tickets=5, tickets_available=0)
    resp_sold_out = await client.post(
        f"/api/v1/events/{sold_out.id}/bookings",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
        json={"quantity": 1},
    )
    assert resp_sold_out.status_code == 409
    assert "sold out" in resp_sold_out.json()["detail"].lower()

    limited = await make_event(total_tickets=5, tickets_available=2)
    resp_too_many = await client.post(
        f"/api/v1/events/{limited.id}/bookings",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
        json={"quantity": 3},
    )
    assert resp_too_many.status_code == 409
    assert "not enough tickets" in resp_too_many.json()["detail"].lower()


@pytest.mark.parametrize("bad_quantity", [0, -1])
@pytest.mark.asyncio
async def test_create_booking_invalid_quantity_rejected(
    client: AsyncClient,
    attendee_user: User,
    make_event: Any,
    bad_quantity: int,
) -> None:
    """Quantity must be >= 1."""
    event = await make_event(total_tickets=5)
    response = await client.post(
        f"/api/v1/events/{event.id}/bookings",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
        json={"quantity": bad_quantity},
    )
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_list_my_bookings_pagination_filtering_and_soft_delete_exclusion(
    client: AsyncClient,
    db_session: AsyncSession,
    attendee_user: User,
    other_attendee_user: User,
    make_event: Any,
) -> None:
    """GET /bookings/me returns paginated, filtered bookings excluding soft-deleted and others'."""
    event_a = await make_event(title="Event Alpha", total_tickets=20)
    event_b = await make_event(title="Event Beta", total_tickets=20)

    r1 = await client.post(
        f"/api/v1/events/{event_a.id}/bookings",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
        json={"quantity": 1},
    )
    r2 = await client.post(
        f"/api/v1/events/{event_b.id}/bookings",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
        json={"quantity": 2},
    )
    r3 = await client.post(
        f"/api/v1/events/{event_a.id}/bookings",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
        json={"quantity": 1},
    )
    # Other user's booking must never appear in attendee_user's list.
    await client.post(
        f"/api/v1/events/{event_a.id}/bookings",
        headers=other_attendee_user.headers,  # type: ignore[attr-defined]
        json={"quantity": 1},
    )

    assert r1.status_code == 201
    assert r2.status_code == 201
    assert r3.status_code == 201

    # Cancel booking #1 and soft-delete booking #3.
    cancel_resp = await client.delete(
        f"/api/v1/bookings/{r1.json()['id']}",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
    )
    assert cancel_resp.status_code == 200

    b3 = (
        await db_session.execute(select(Booking).where(Booking.id == uuid.UUID(r3.json()["id"])))
    ).scalar_one()
    b3.deleted_at = datetime.now(UTC)
    await db_session.commit()

    page1 = await client.get(
        "/api/v1/bookings/me?page=1&size=1",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
    )
    assert page1.status_code == 200
    body1 = page1.json()
    assert body1["total"] == 2
    assert body1["page"] == 1
    assert body1["size"] == 1
    assert len(body1["items"]) == 1

    confirmed_only = await client.get(
        "/api/v1/bookings/me?status=confirmed",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
    )
    assert confirmed_only.status_code == 200
    assert confirmed_only.json()["total"] == 1
    assert confirmed_only.json()["items"][0]["id"] == r2.json()["id"]

    cancelled_only = await client.get(
        "/api/v1/bookings/me?status=cancelled",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
    )
    assert cancelled_only.status_code == 200
    assert cancelled_only.json()["total"] == 1
    assert cancelled_only.json()["items"][0]["id"] == r1.json()["id"]


@pytest.mark.asyncio
async def test_get_and_cancel_booking_ownership_and_admin_override(
    client: AsyncClient,
    db_session: AsyncSession,
    attendee_user: User,
    other_attendee_user: User,
    admin_user: User,
    make_event: Any,
) -> None:
    """Owner and admin can view/cancel a booking; other users are rejected with 403."""
    event = await make_event(total_tickets=10)
    created = await client.post(
        f"/api/v1/events/{event.id}/bookings",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
        json={"quantity": 2},
    )
    booking_id = created.json()["id"]

    # Owner GET
    own_get = await client.get(
        f"/api/v1/bookings/{booking_id}",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
    )
    assert own_get.status_code == 200

    # Other attendee GET & DELETE -> 403 (IDOR protection)
    other_get = await client.get(
        f"/api/v1/bookings/{booking_id}",
        headers=other_attendee_user.headers,  # type: ignore[attr-defined]
    )
    assert other_get.status_code == 403

    other_del = await client.delete(
        f"/api/v1/bookings/{booking_id}",
        headers=other_attendee_user.headers,  # type: ignore[attr-defined]
    )
    assert other_del.status_code == 403

    # Admin GET & DELETE -> 200
    admin_get = await client.get(
        f"/api/v1/bookings/{booking_id}",
        headers=admin_user.headers,  # type: ignore[attr-defined]
    )
    assert admin_get.status_code == 200

    admin_del = await client.delete(
        f"/api/v1/bookings/{booking_id}",
        headers=admin_user.headers,  # type: ignore[attr-defined]
    )
    assert admin_del.status_code == 200
    assert admin_del.json()["status"] == BookingStatus.CANCELLED.value

    await db_session.refresh(event)
    assert event.tickets_available == 10


@pytest.mark.asyncio
async def test_cancel_booking_is_idempotent_and_restores_tickets_once(
    client: AsyncClient,
    db_session: AsyncSession,
    attendee_user: User,
    make_event: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Cancelling twice returns tickets once, logs one audit row, and fires hooks once."""
    event = await make_event(total_tickets=8)
    created = await client.post(
        f"/api/v1/events/{event.id}/bookings",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
        json={"quantity": 3},
    )
    booking_id = created.json()["id"]

    cancel_hooks: list[str] = []

    async def fake_cancelled(**_kwargs: Any) -> None:
        cancel_hooks.append("cancelled")

    async def fake_availability(**_kwargs: Any) -> None:
        cancel_hooks.append("availability")

    monkeypatch.setattr(hooks, "on_booking_cancelled", fake_cancelled)
    monkeypatch.setattr(hooks, "on_event_availability_changed", fake_availability)

    first = await client.delete(
        f"/api/v1/bookings/{booking_id}",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
    )
    assert first.status_code == 200
    assert first.json()["status"] == BookingStatus.CANCELLED.value
    assert first.json()["event"]["tickets_available"] == 8

    second = await client.delete(
        f"/api/v1/bookings/{booking_id}",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
    )
    assert second.status_code == 200
    assert second.json()["status"] == BookingStatus.CANCELLED.value
    assert second.json()["event"]["tickets_available"] == 8

    await db_session.refresh(event)
    assert event.tickets_available == 8

    cancel_audits = (
        (
            await db_session.execute(
                select(AuditLog).where(
                    AuditLog.entity_type == "Booking",
                    AuditLog.entity_id == uuid.UUID(booking_id),
                    AuditLog.action == "BOOKING_CANCEL",
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(cancel_audits) == 1
    assert cancel_hooks == ["cancelled", "availability"]


@pytest.mark.asyncio
async def test_cancel_booking_restrictions_for_past_completed_and_deleted_events(
    client: AsyncClient,
    db_session: AsyncSession,
    attendee_user: User,
    admin_user: User,
    make_event: Any,
) -> None:
    """Attendees cannot cancel bookings on past, non-published, or deleted events; admins can override non-deleted."""
    past_event = await make_event(total_tickets=10)
    completed_event = await make_event(total_tickets=10)
    deleted_event = await make_event(total_tickets=10)

    b_past = (
        await client.post(
            f"/api/v1/events/{past_event.id}/bookings",
            headers=attendee_user.headers,  # type: ignore[attr-defined]
            json={"quantity": 1},
        )
    ).json()["id"]
    b_completed = (
        await client.post(
            f"/api/v1/events/{completed_event.id}/bookings",
            headers=attendee_user.headers,  # type: ignore[attr-defined]
            json={"quantity": 1},
        )
    ).json()["id"]
    b_deleted = (
        await client.post(
            f"/api/v1/events/{deleted_event.id}/bookings",
            headers=attendee_user.headers,  # type: ignore[attr-defined]
            json={"quantity": 1},
        )
    ).json()["id"]

    past_event.starts_at = datetime.now(UTC) - timedelta(hours=1)
    completed_event.status = EventStatus.COMPLETED
    deleted_event.deleted_at = datetime.now(UTC)
    await db_session.commit()

    past_resp = await client.delete(
        f"/api/v1/bookings/{b_past}",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
    )
    assert past_resp.status_code == 409

    comp_resp = await client.delete(
        f"/api/v1/bookings/{b_completed}",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
    )
    assert comp_resp.status_code == 409

    del_resp = await client.delete(
        f"/api/v1/bookings/{b_deleted}",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
    )
    assert del_resp.status_code == 404

    # Admin can still cancel a booking on a past/completed non-deleted event.
    admin_past = await client.delete(
        f"/api/v1/bookings/{b_past}",
        headers=admin_user.headers,  # type: ignore[attr-defined]
    )
    assert admin_past.status_code == 200
    assert admin_past.json()["status"] == BookingStatus.CANCELLED.value


@pytest.mark.asyncio
async def test_booking_quantity_and_large_total_price_bounds(
    client: AsyncClient,
    attendee_user: User,
    make_event: Any,
) -> None:
    """Booking quantity > 10_000 is rejected with 422; large valid bookings within Numeric(14,2) succeed."""
    event = await make_event(total_tickets=20_000, price=Decimal("99999999.99"))

    too_many = await client.post(
        f"/api/v1/events/{event.id}/bookings",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
        json={"quantity": 10_001},
    )
    assert too_many.status_code == 422

    # 10_000 * 99_999_999.99 = 999_999_999_900.00 fits inside Numeric(14, 2) without 500.
    max_valid = await client.post(
        f"/api/v1/events/{event.id}/bookings",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
        json={"quantity": 10_000},
    )
    assert max_valid.status_code == 201
    assert max_valid.json()["total_price"] == "999999999900.00"


@pytest.mark.asyncio
async def test_booking_queries_exclude_soft_deleted_events(
    client: AsyncClient,
    db_session: AsyncSession,
    attendee_user: User,
    make_event: Any,
) -> None:
    """GET /bookings/me and GET /bookings/{id} hide bookings for soft-deleted events."""
    active_ev = await make_event(total_tickets=10)
    deleted_ev = await make_event(total_tickets=10)

    b_active = (
        await client.post(
            f"/api/v1/events/{active_ev.id}/bookings",
            headers=attendee_user.headers,  # type: ignore[attr-defined]
            json={"quantity": 1},
        )
    ).json()["id"]
    b_deleted_ev = (
        await client.post(
            f"/api/v1/events/{deleted_ev.id}/bookings",
            headers=attendee_user.headers,  # type: ignore[attr-defined]
            json={"quantity": 1},
        )
    ).json()["id"]

    deleted_ev.deleted_at = datetime.now(UTC)
    await db_session.commit()

    my_bookings = await client.get(
        "/api/v1/bookings/me",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
    )
    assert my_bookings.status_code == 200
    assert [item["id"] for item in my_bookings.json()["items"]] == [b_active]

    single_deleted = await client.get(
        f"/api/v1/bookings/{b_deleted_ev}",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
    )
    assert single_deleted.status_code == 404
