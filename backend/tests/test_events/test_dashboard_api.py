import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit import AuditLog
from app.models.booking import Booking, BookingStatus
from app.models.event import Event, EventStatus
from app.models.user import User


@pytest.mark.asyncio
async def test_dashboard_endpoints_rbac_matrix(
    client: AsyncClient,
    attendee_user: User,
    organizer_user: User,
    second_organizer: User,
    deactivated_user: User,
    event_factory: Any,
) -> None:
    """Only active organizers (own events) and admins can access dashboard/event-bookings endpoints."""
    other_event = await event_factory(second_organizer, title="Other Org Event")

    for url in (
        "/api/v1/events/mine",
        "/api/v1/events/stats",
        f"/api/v1/events/{other_event.id}/bookings",
    ):
        assert (await client.get(url)).status_code == 401
        assert (
            await client.get(
                url,
                headers=deactivated_user.headers,  # type: ignore[attr-defined]
            )
        ).status_code == 401
        assert (
            await client.get(
                url,
                headers=attendee_user.headers,  # type: ignore[attr-defined]
            )
        ).status_code == 403

    # Organizer A cannot read Organizer B's event bookings -> 403 (IDOR)
    idor_resp = await client.get(
        f"/api/v1/events/{other_event.id}/bookings",
        headers=organizer_user.headers,  # type: ignore[attr-defined]
    )
    assert idor_resp.status_code == 403

    # Missing event -> 404
    assert (
        await client.get(
            f"/api/v1/events/{uuid.uuid4()}/bookings",
            headers=organizer_user.headers,  # type: ignore[attr-defined]
        )
    ).status_code == 404


@pytest.mark.asyncio
async def test_managed_events_stats_and_event_bookings_scoping_and_accuracy(
    client: AsyncClient,
    db_session: AsyncSession,
    organizer_user: User,
    second_organizer: User,
    attendee_user: User,
    admin_user: User,
    event_factory: Any,
) -> None:
    """Verify per-organizer isolation, admin platform-wide stats, sales accuracy, and bookings list."""
    ev_pub = await event_factory(
        organizer_user,
        title="Org1 Published Concert",
        status=EventStatus.PUBLISHED,
        price=Decimal("50.00"),
        total_tickets=30,
        tickets_available=25,
    )
    ev_draft = await event_factory(
        organizer_user,
        title="Org1 Draft Workshop",
        status=EventStatus.DRAFT,
        price=Decimal("20.00"),
        total_tickets=15,
    )
    ev_deleted = await event_factory(
        organizer_user,
        title="Org1 Soft Deleted",
        status=EventStatus.PUBLISHED,
        price=Decimal("100.00"),
        total_tickets=10,
    )
    ev_other = await event_factory(
        second_organizer,
        title="Org2 Popular Festival",
        status=EventStatus.PUBLISHED,
        price=Decimal("80.00"),
        total_tickets=50,
        tickets_available=40,
    )
    ev_deleted.deleted_at = datetime.now(UTC)

    created_event_ids = [ev_pub.id, ev_draft.id, ev_deleted.id, ev_other.id]
    now = datetime.now(UTC)

    # Bookings:
    # - 2 confirmed on ev_pub (qty 2 + 3 = 5 tickets, revenue = 250.00)
    # - 1 cancelled on ev_pub (must be excluded from sales/revenue, included in bookings list)
    # - 1 soft-deleted confirmed on ev_pub (excluded from everything)
    # - 1 confirmed on ev_other (qty 10, revenue = 800.00)
    b1 = Booking(
        user_id=attendee_user.id,
        event_id=ev_pub.id,
        quantity=2,
        total_price=Decimal("100.00"),
        status=BookingStatus.CONFIRMED,
        created_at=now - timedelta(days=1),
    )
    b2 = Booking(
        user_id=attendee_user.id,
        event_id=ev_pub.id,
        quantity=3,
        total_price=Decimal("150.00"),
        status=BookingStatus.CONFIRMED,
        created_at=now,
    )
    b_cancelled = Booking(
        user_id=attendee_user.id,
        event_id=ev_pub.id,
        quantity=4,
        total_price=Decimal("200.00"),
        status=BookingStatus.CANCELLED,
        created_at=now,
    )
    b_deleted = Booking(
        user_id=attendee_user.id,
        event_id=ev_pub.id,
        quantity=1,
        total_price=Decimal("50.00"),
        status=BookingStatus.CONFIRMED,
        deleted_at=now,
    )
    b_other = Booking(
        user_id=attendee_user.id,
        event_id=ev_other.id,
        quantity=10,
        total_price=Decimal("800.00"),
        status=BookingStatus.CONFIRMED,
        created_at=now,
    )
    db_session.add_all([b1, b2, b_cancelled, b_deleted, b_other])
    await db_session.commit()

    try:
        # 1. GET /events/mine for organizer_user sees ONLY Org1's 2 active events (pub + draft)
        mine_resp = await client.get(
            "/api/v1/events/mine",
            headers=organizer_user.headers,  # type: ignore[attr-defined]
        )
        assert mine_resp.status_code == 200
        mine_body = mine_resp.json()
        assert mine_body["total"] == 2
        by_id = {item["id"]: item for item in mine_body["items"]}
        assert str(ev_pub.id) in by_id
        assert str(ev_draft.id) in by_id
        assert str(ev_deleted.id) not in by_id
        assert str(ev_other.id) not in by_id

        assert by_id[str(ev_pub.id)]["tickets_sold"] == 5
        assert by_id[str(ev_pub.id)]["revenue"] == "250.00"
        assert by_id[str(ev_pub.id)]["bookings_count"] == 2
        assert by_id[str(ev_draft.id)]["tickets_sold"] == 0
        assert by_id[str(ev_draft.id)]["revenue"] == "0.00"

        # Status & search filters on /events/mine
        draft_only = await client.get(
            "/api/v1/events/mine?status=draft&search=workshop",
            headers=organizer_user.headers,  # type: ignore[attr-defined]
        )
        assert draft_only.status_code == 200
        assert draft_only.json()["total"] == 1
        assert draft_only.json()["items"][0]["id"] == str(ev_draft.id)

        # 2. GET /events/stats for organizer_user is strictly scoped to Org1
        org_stats = await client.get(
            "/api/v1/events/stats",
            headers=organizer_user.headers,  # type: ignore[attr-defined]
        )
        assert org_stats.status_code == 200
        stats_data = org_stats.json()
        assert stats_data["total_events"] == 2
        assert stats_data["published_events"] == 1
        assert stats_data["total_tickets_sold"] == 5
        assert stats_data["total_revenue"] == "250.00"
        assert stats_data["total_bookings"] == 2
        assert len(stats_data["sales_over_time"]) == 2
        assert stats_data["revenue_by_event"][0]["event_id"] == str(ev_pub.id)

        # 3. GET /events/stats for admin includes both Org1 and Org2
        admin_stats = await client.get(
            "/api/v1/events/stats",
            headers=admin_user.headers,  # type: ignore[attr-defined]
        )
        assert admin_stats.status_code == 200
        adm_data = admin_stats.json()
        assert adm_data["total_events"] >= 3
        assert adm_data["total_tickets_sold"] >= 15
        assert Decimal(adm_data["total_revenue"]) >= Decimal("1050.00")

        # 4. GET /events/{id}/bookings for organizer & admin
        bookings_resp = await client.get(
            f"/api/v1/events/{ev_pub.id}/bookings",
            headers=organizer_user.headers,  # type: ignore[attr-defined]
        )
        assert bookings_resp.status_code == 200
        bk_body = bookings_resp.json()
        # Includes 2 confirmed + 1 cancelled; excludes soft-deleted b_deleted
        assert bk_body["total"] == 3
        assert bk_body["items"][0]["user"]["email"] == attendee_user.email

        confirmed_only = await client.get(
            f"/api/v1/events/{ev_pub.id}/bookings?status=confirmed",
            headers=admin_user.headers,  # type: ignore[attr-defined]
        )
        assert confirmed_only.status_code == 200
        assert confirmed_only.json()["total"] == 2
    finally:
        await db_session.rollback()
        await db_session.execute(delete(Booking).where(Booking.event_id.in_(created_event_ids)))
        await db_session.execute(
            delete(AuditLog).where(
                AuditLog.entity_type == "Event",
                AuditLog.entity_id.in_(created_event_ids),
            )
        )
        await db_session.execute(delete(Event).where(Event.id.in_(created_event_ids)))
        await db_session.commit()
