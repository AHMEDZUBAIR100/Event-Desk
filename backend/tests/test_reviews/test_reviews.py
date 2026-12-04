import asyncio
import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi import HTTPException
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import settings
from app.models.audit import AuditLog
from app.models.booking import BookingStatus
from app.models.event import EventStatus
from app.models.review import Review
from app.models.user import User
from app.reviews import service as review_service
from app.reviews.mentions import parse_mentions, resolve_mentioned_users
from app.schemas.reviews import ReviewCreate

# ---------------------------------------------------------------------------
# Confirmed booking requirement
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_only_users_with_confirmed_booking_can_review(
    client: AsyncClient,
    attendee_user: User,
    second_attendee_user: User,
    organizer_user: User,
    admin_user: User,
    make_review_event: Any,
    make_booking: Any,
) -> None:
    """Only users with an active confirmed booking can create a top-level review."""
    event = await make_review_event()

    # Unauthenticated -> 401
    unauth = await client.post(
        f"/api/v1/events/{event.id}/reviews",
        json={"rating": 5, "comment": "Unauthenticated"},
    )
    assert unauth.status_code == 401

    # No booking -> 403
    no_booking = await client.post(
        f"/api/v1/events/{event.id}/reviews",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
        json={"rating": 5, "comment": "Never booked"},
    )
    assert no_booking.status_code == 403

    # Organizer and admin without a confirmed booking cannot submit a top-level review -> 403
    org_resp = await client.post(
        f"/api/v1/events/{event.id}/reviews",
        headers=organizer_user.headers,  # type: ignore[attr-defined]
        json={"rating": 5, "comment": "Organizer self-review"},
    )
    assert org_resp.status_code == 403

    admin_resp = await client.post(
        f"/api/v1/events/{event.id}/reviews",
        headers=admin_user.headers,  # type: ignore[attr-defined]
        json={"rating": 5, "comment": "Admin without booking"},
    )
    assert admin_resp.status_code == 403

    # Pending, cancelled, or soft-deleted bookings are rejected -> 403
    await make_booking(user=second_attendee_user, event=event, status=BookingStatus.PENDING)
    pending_resp = await client.post(
        f"/api/v1/events/{event.id}/reviews",
        headers=second_attendee_user.headers,  # type: ignore[attr-defined]
        json={"rating": 4, "comment": "Still pending"},
    )
    assert pending_resp.status_code == 403

    await make_booking(user=attendee_user, event=event, status=BookingStatus.CANCELLED)
    cancelled_resp = await client.post(
        f"/api/v1/events/{event.id}/reviews",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
        json={"rating": 4, "comment": "Cancelled booking"},
    )
    assert cancelled_resp.status_code == 403

    await make_booking(
        user=attendee_user,
        event=event,
        status=BookingStatus.CONFIRMED,
        deleted_at=datetime.now(UTC),
    )
    soft_del_resp = await client.post(
        f"/api/v1/events/{event.id}/reviews",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
        json={"rating": 4, "comment": "Soft-deleted booking"},
    )
    assert soft_del_resp.status_code == 403

    # Active confirmed booking succeeds -> 201
    await make_booking(user=attendee_user, event=event, status=BookingStatus.CONFIRMED)
    ok_resp = await client.post(
        f"/api/v1/events/{event.id}/reviews",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
        json={"rating": 5, "comment": "Amazing event!"},
    )
    assert ok_resp.status_code == 201
    body = ok_resp.json()
    assert body["rating"] == 5
    assert body["comment"] == "Amazing event!"
    assert body["user_id"] == str(attendee_user.id)
    assert body["author"]["id"] == str(attendee_user.id)
    assert "deleted_at" not in body


# ---------------------------------------------------------------------------
# Rating validation (1-5) and one review per user per event
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("bad_rating", [0, -1, 6, None])
@pytest.mark.asyncio
async def test_rating_must_be_between_1_and_5_for_top_level_reviews(
    client: AsyncClient,
    attendee_user: User,
    make_review_event: Any,
    make_booking: Any,
    bad_rating: int | None,
) -> None:
    """Ratings outside 1-5 or omitted on top-level reviews return 422."""
    event = await make_review_event()
    await make_booking(user=attendee_user, event=event, status=BookingStatus.CONFIRMED)

    payload: dict[str, Any] = {"comment": "Testing rating bounds"}
    if bad_rating is not None:
        payload["rating"] = bad_rating

    resp = await client.post(
        f"/api/v1/events/{event.id}/reviews",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
        json=payload,
    )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_one_review_per_user_per_event_and_re_review_after_soft_delete(
    client: AsyncClient,
    attendee_user: User,
    make_review_event: Any,
    make_booking: Any,
) -> None:
    """A user can write one active review per event, multiple across events, and re-review after delete."""
    event_one = await make_review_event(title="Event One")
    event_two = await make_review_event(title="Event Two")
    await make_booking(user=attendee_user, event=event_one, status=BookingStatus.CONFIRMED)
    await make_booking(user=attendee_user, event=event_two, status=BookingStatus.CONFIRMED)

    first = await client.post(
        f"/api/v1/events/{event_one.id}/reviews",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
        json={"rating": 4, "comment": "First review"},
    )
    assert first.status_code == 201
    review_id = first.json()["id"]

    # Second review on same event -> 409
    dup = await client.post(
        f"/api/v1/events/{event_one.id}/reviews",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
        json={"rating": 5, "comment": "Duplicate review"},
    )
    assert dup.status_code == 409

    # Reviewing a different event -> 201
    other_event = await client.post(
        f"/api/v1/events/{event_two.id}/reviews",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
        json={"rating": 3, "comment": "Different event"},
    )
    assert other_event.status_code == 201

    # Soft-delete the first review, then create a new one on event_one -> 201
    del_resp = await client.delete(
        f"/api/v1/reviews/{review_id}",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
    )
    assert del_resp.status_code == 204

    rereview = await client.post(
        f"/api/v1/events/{event_one.id}/reviews",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
        json={"rating": 5, "comment": "Updated experience after re-review"},
    )
    assert rereview.status_code == 201
    assert rereview.json()["id"] != review_id


# ---------------------------------------------------------------------------
# Replies (one level deep, organizer or admin only, no reply-to-reply)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_replies_permissions_and_one_level_depth(
    client: AsyncClient,
    attendee_user: User,
    second_attendee_user: User,
    organizer_user: User,
    second_organizer_user: User,
    admin_user: User,
    make_review_event: Any,
    make_booking: Any,
) -> None:
    """Only the event organizer or admin can reply, max depth is 1, and replies have no rating."""
    event_a = await make_review_event(title="Organizer A Event")
    event_b = await make_review_event(title="Organizer B Event")
    await make_booking(user=attendee_user, event=event_a, status=BookingStatus.CONFIRMED)
    await make_booking(user=second_attendee_user, event=event_a, status=BookingStatus.CONFIRMED)
    await make_booking(user=attendee_user, event=event_b, status=BookingStatus.CONFIRMED)

    r1 = (
        await client.post(
            f"/api/v1/events/{event_a.id}/reviews",
            headers=attendee_user.headers,  # type: ignore[attr-defined]
            json={"rating": 5, "comment": "Loved event A!"},
        )
    ).json()
    r2 = (
        await client.post(
            f"/api/v1/events/{event_a.id}/reviews",
            headers=second_attendee_user.headers,  # type: ignore[attr-defined]
            json={"rating": 4, "comment": "Also loved event A!"},
        )
    ).json()
    rb = (
        await client.post(
            f"/api/v1/events/{event_b.id}/reviews",
            headers=attendee_user.headers,  # type: ignore[attr-defined]
            json={"rating": 4, "comment": "Event B review"},
        )
    ).json()

    # Attendee cannot reply via either endpoint -> 403
    att_reply1 = await client.post(
        f"/api/v1/reviews/{r1['id']}/replies",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
        json={"comment": "Self reply"},
    )
    assert att_reply1.status_code == 403

    att_reply2 = await client.post(
        f"/api/v1/events/{event_a.id}/reviews",
        headers=second_attendee_user.headers,  # type: ignore[attr-defined]
        json={"parent_id": r1["id"], "comment": "Attendee reply"},
    )
    assert att_reply2.status_code == 403

    # Different organizer cannot reply -> 403 (IDOR)
    other_org_reply = await client.post(
        f"/api/v1/reviews/{r1['id']}/replies",
        headers=second_organizer_user.headers,  # type: ignore[attr-defined]
        json={"comment": "Not my event"},
    )
    assert other_org_reply.status_code == 403

    # Cross-event parent_id via POST /events/{id}/reviews -> 404
    cross_event = await client.post(
        f"/api/v1/events/{event_a.id}/reviews",
        headers=organizer_user.headers,  # type: ignore[attr-defined]
        json={"parent_id": rb["id"], "comment": "Wrong event"},
    )
    assert cross_event.status_code == 404

    # Reply with rating via POST /events/{id}/reviews -> 422
    reply_with_rating = await client.post(
        f"/api/v1/events/{event_a.id}/reviews",
        headers=organizer_user.headers,  # type: ignore[attr-defined]
        json={"parent_id": r1["id"], "rating": 5, "comment": "No rating allowed"},
    )
    assert reply_with_rating.status_code == 422

    # Organizer replies to r1 via /reviews/{id}/replies -> 201
    org_reply = await client.post(
        f"/api/v1/reviews/{r1['id']}/replies",
        headers=organizer_user.headers,  # type: ignore[attr-defined]
        json={"comment": "Thanks for coming!"},
    )
    assert org_reply.status_code == 201
    org_reply_body = org_reply.json()
    assert org_reply_body["parent_id"] == r1["id"]
    assert org_reply_body["rating"] is None

    # Organizer can reply to a second review (r2) on the same event via parent_id -> 201
    org_reply_2 = await client.post(
        f"/api/v1/events/{event_a.id}/reviews",
        headers=organizer_user.headers,  # type: ignore[attr-defined]
        json={"parent_id": r2["id"], "comment": "Appreciate your feedback too!"},
    )
    assert org_reply_2.status_code == 201

    # Admin can reply -> 201
    admin_reply = await client.post(
        f"/api/v1/reviews/{r1['id']}/replies",
        headers=admin_user.headers,  # type: ignore[attr-defined]
        json={"comment": "Admin follow-up"},
    )
    assert admin_reply.status_code == 201

    # Reply to a reply is rejected -> 400 on both endpoints
    nested_1 = await client.post(
        f"/api/v1/reviews/{org_reply_body['id']}/replies",
        headers=organizer_user.headers,  # type: ignore[attr-defined]
        json={"comment": "Nested reply"},
    )
    assert nested_1.status_code == 400

    nested_2 = await client.post(
        f"/api/v1/events/{event_a.id}/reviews",
        headers=admin_user.headers,  # type: ignore[attr-defined]
        json={"parent_id": org_reply_body["id"], "comment": "Nested via events route"},
    )
    assert nested_2.status_code == 400


# ---------------------------------------------------------------------------
# Edit, Delete, Soft-delete isolation, Listing & Audit logs
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_edit_delete_permissions_and_soft_delete_isolation(
    client: AsyncClient,
    db_session: AsyncSession,
    attendee_user: User,
    second_attendee_user: User,
    organizer_user: User,
    admin_user: User,
    make_review_event: Any,
    make_booking: Any,
) -> None:
    """Authors edit/delete own reviews; admin can edit/delete any; soft-deletes cascade to replies."""
    event = await make_review_event()
    await make_booking(user=attendee_user, event=event, status=BookingStatus.CONFIRMED)
    await make_booking(user=second_attendee_user, event=event, status=BookingStatus.CONFIRMED)

    rev1 = (
        await client.post(
            f"/api/v1/events/{event.id}/reviews",
            headers=attendee_user.headers,  # type: ignore[attr-defined]
            json={"rating": 2, "comment": "Needs improvement"},
        )
    ).json()
    rev2 = (
        await client.post(
            f"/api/v1/events/{event.id}/reviews",
            headers=second_attendee_user.headers,  # type: ignore[attr-defined]
            json={"rating": 4, "comment": "Pretty good"},
        )
    ).json()

    org_reply = (
        await client.post(
            f"/api/v1/reviews/{rev1['id']}/replies",
            headers=organizer_user.headers,  # type: ignore[attr-defined]
            json={"comment": "We will improve!"},
        )
    ).json()

    # Other attendee and event organizer cannot edit/delete attendee's review -> 403
    assert (
        await client.patch(
            f"/api/v1/reviews/{rev1['id']}",
            headers=second_attendee_user.headers,  # type: ignore[attr-defined]
            json={"comment": "Hijack"},
        )
    ).status_code == 403
    assert (
        await client.delete(
            f"/api/v1/reviews/{rev1['id']}",
            headers=organizer_user.headers,  # type: ignore[attr-defined]
        )
    ).status_code == 403

    # Author edits own review -> 200
    edited = await client.patch(
        f"/api/v1/reviews/{rev1['id']}",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
        json={"rating": 5, "comment": "Actually it was great!"},
    )
    assert edited.status_code == 200
    assert edited.json()["rating"] == 5
    assert len(edited.json()["replies"]) == 1

    # Editing a reply with a rating -> 422; empty/blank PATCH -> 422
    assert (
        await client.patch(
            f"/api/v1/reviews/{org_reply['id']}",
            headers=organizer_user.headers,  # type: ignore[attr-defined]
            json={"rating": 5},
        )
    ).status_code == 422
    assert (
        await client.patch(
            f"/api/v1/reviews/{rev1['id']}",
            headers=attendee_user.headers,  # type: ignore[attr-defined]
            json={},
        )
    ).status_code == 422
    assert (
        await client.patch(
            f"/api/v1/reviews/{rev1['id']}",
            headers=attendee_user.headers,  # type: ignore[attr-defined]
            json={"comment": "   "},
        )
    ).status_code == 422

    # Admin edits organizer's reply and second attendee's review -> 200
    admin_reply_edit = await client.patch(
        f"/api/v1/reviews/{org_reply['id']}",
        headers=admin_user.headers,  # type: ignore[attr-defined]
        json={"comment": "Moderated organizer reply"},
    )
    assert admin_reply_edit.status_code == 200
    assert admin_reply_edit.json()["comment"] == "Moderated organizer reply"

    admin_rev_edit = await client.patch(
        f"/api/v1/reviews/{rev2['id']}",
        headers=admin_user.headers,  # type: ignore[attr-defined]
        json={"rating": 5},
    )
    assert admin_rev_edit.status_code == 200
    assert admin_rev_edit.json()["rating"] == 5

    # Listing returns both reviews and average_rating == 5.0
    listed = await client.get(f"/api/v1/events/{event.id}/reviews")
    assert listed.status_code == 200
    assert listed.json()["total"] == 2
    assert listed.json()["average_rating"] == 5.0

    # Admin deletes rev1 -> soft-deleted, cascades to org_reply
    admin_del = await client.delete(
        f"/api/v1/reviews/{rev1['id']}",
        headers=admin_user.headers,  # type: ignore[attr-defined]
    )
    assert admin_del.status_code == 204

    # DB rows retained with deleted_at set
    rev1_row = (
        await db_session.execute(select(Review).where(Review.id == uuid.UUID(rev1["id"])))
    ).scalar_one()
    reply_row = (
        await db_session.execute(select(Review).where(Review.id == uuid.UUID(org_reply["id"])))
    ).scalar_one()
    assert rev1_row.deleted_at is not None
    assert reply_row.deleted_at is not None

    # Subsequent operations on soft-deleted review or reply -> 404
    assert (
        await client.patch(
            f"/api/v1/reviews/{rev1['id']}",
            headers=admin_user.headers,  # type: ignore[attr-defined]
            json={"comment": "Ghost edit"},
        )
    ).status_code == 404
    assert (
        await client.delete(
            f"/api/v1/reviews/{org_reply['id']}",
            headers=admin_user.headers,  # type: ignore[attr-defined]
        )
    ).status_code == 404
    assert (
        await client.post(
            f"/api/v1/reviews/{rev1['id']}/replies",
            headers=organizer_user.headers,  # type: ignore[attr-defined]
            json={"comment": "Reply to deleted"},
        )
    ).status_code == 404

    # Listing now shows only rev2
    after_del = await client.get(f"/api/v1/events/{event.id}/reviews")
    assert after_del.status_code == 200
    assert after_del.json()["total"] == 1
    assert after_del.json()["items"][0]["id"] == rev2["id"]

    # Audit log rows recorded for create, reply, update, delete
    audits = list(
        (await db_session.execute(select(AuditLog.action).where(AuditLog.entity_type == "Review")))
        .scalars()
        .all()
    )
    for expected in ("REVIEW_CREATE", "REVIEW_REPLY_CREATE", "REVIEW_UPDATE", "REVIEW_DELETE"):
        assert expected in audits


@pytest.mark.asyncio
async def test_soft_deleting_single_reply_hides_reply_only(
    client: AsyncClient,
    attendee_user: User,
    organizer_user: User,
    make_review_event: Any,
    make_booking: Any,
) -> None:
    """Deleting a reply removes only the reply while keeping the parent review visible."""
    event = await make_review_event()
    await make_booking(user=attendee_user, event=event, status=BookingStatus.CONFIRMED)

    parent = (
        await client.post(
            f"/api/v1/events/{event.id}/reviews",
            headers=attendee_user.headers,  # type: ignore[attr-defined]
            json={"rating": 4, "comment": "Good venue"},
        )
    ).json()
    reply = (
        await client.post(
            f"/api/v1/reviews/{parent['id']}/replies",
            headers=organizer_user.headers,  # type: ignore[attr-defined]
            json={"comment": "Thank you!"},
        )
    ).json()

    del_reply = await client.delete(
        f"/api/v1/reviews/{reply['id']}",
        headers=organizer_user.headers,  # type: ignore[attr-defined]
    )
    assert del_reply.status_code == 204

    listed = await client.get(f"/api/v1/events/{event.id}/reviews")
    assert listed.status_code == 200
    assert listed.json()["total"] == 1
    assert listed.json()["items"][0]["replies"] == []


@pytest.mark.asyncio
async def test_list_reviews_pagination_and_draft_event_404(
    client: AsyncClient,
    attendee_user: User,
    second_attendee_user: User,
    make_review_event: Any,
    make_booking: Any,
) -> None:
    """Draft and soft-deleted events return 404; published/completed paginate deterministically."""
    draft = await make_review_event(status=EventStatus.DRAFT)
    assert (await client.get(f"/api/v1/events/{draft.id}/reviews")).status_code == 404

    completed = await make_review_event(status=EventStatus.COMPLETED)
    await make_booking(user=attendee_user, event=completed, status=BookingStatus.CONFIRMED)
    await make_booking(user=second_attendee_user, event=completed, status=BookingStatus.CONFIRMED)

    await client.post(
        f"/api/v1/events/{completed.id}/reviews",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
        json={"rating": 3, "comment": "First"},
    )
    await client.post(
        f"/api/v1/events/{completed.id}/reviews",
        headers=second_attendee_user.headers,  # type: ignore[attr-defined]
        json={"rating": 5, "comment": "Second"},
    )

    page1 = await client.get(f"/api/v1/events/{completed.id}/reviews?page=1&size=1")
    assert page1.status_code == 200
    body = page1.json()
    assert body["total"] == 2
    assert body["page"] == 1
    assert body["size"] == 1
    assert len(body["items"]) == 1
    assert body["average_rating"] == 4.0


# ---------------------------------------------------------------------------
# @mention parsing and user resolution
# ---------------------------------------------------------------------------


def test_parse_mentions_unit() -> None:
    """parse_mentions normalizes handles/emails, strips punctuation, and ignores plain emails."""
    text = (
        "Thanks @Alice_Smith, @alice_smith! Contact info@example.com or "
        "ping @bob@example.com. Also @Carol-99..."
    )
    assert parse_mentions(text) == ["alice_smith", "bob@example.com", "carol-99"]


@pytest.mark.asyncio
async def test_resolve_mentioned_users_and_review_mentions_field(
    client: AsyncClient,
    db_session: AsyncSession,
    attendee_user: User,
    second_attendee_user: User,
    deactivated_user: User,
    make_review_event: Any,
    make_booking: Any,
) -> None:
    """API returns parsed @mentions and resolver skips self and deactivated users."""
    event = await make_review_event()
    await make_booking(user=attendee_user, event=event, status=BookingStatus.CONFIRMED)

    other_local = second_attendee_user.email.split("@")[0]
    self_local = attendee_user.email.split("@")[0]
    deact_local = deactivated_user.email.split("@")[0]

    resp = await client.post(
        f"/api/v1/events/{event.id}/reviews",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
        json={
            "rating": 5,
            "comment": (
                f"Shoutout @{other_local} and @{self_local} and @{deact_local}! "
                "Email support@eventdesk.local for info."
            ),
        },
    )
    assert resp.status_code == 201
    mentions = resp.json()["mentions"]
    assert mentions == [other_local.lower(), self_local.lower(), deact_local.lower()]

    resolved = await resolve_mentioned_users(
        db_session,
        mentions,
        exclude_user_id=attendee_user.id,
    )
    assert [u.id for u in resolved] == [second_attendee_user.id]


@pytest.mark.asyncio
async def test_draft_event_review_submission_returns_404(
    client: AsyncClient,
    attendee_user: User,
    make_review_event: Any,
    make_booking: Any,
) -> None:
    """Draft events cannot be reviewed even if a booking row exists."""
    draft = await make_review_event(status=EventStatus.DRAFT)
    await make_booking(user=attendee_user, event=draft, status=BookingStatus.CONFIRMED)

    resp = await client.post(
        f"/api/v1/events/{draft.id}/reviews",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
        json={"rating": 5, "comment": "Draft review should fail"},
    )
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_concurrent_duplicate_reviews_allow_exactly_one(
    db_session: AsyncSession,
    attendee_user: User,
    make_review_event: Any,
    make_booking: Any,
) -> None:
    """5 simultaneous review submissions by the same user allow 1 success and 4 clean 409s."""
    event = await make_review_event(title="Concurrent Review Race")
    await make_booking(user=attendee_user, event=event, status=BookingStatus.CONFIRMED)
    event_id = event.id
    user_id = attendee_user.id

    engine = create_async_engine(settings.ASYNC_DATABASE_URL, poolclass=NullPool)
    session_factory = async_sessionmaker(
        bind=engine,
        expire_on_commit=False,
        autoflush=False,
    )
    barrier = asyncio.Barrier(5)

    async def attempt_review(idx: int) -> tuple[str, int]:
        async with session_factory() as session:
            await barrier.wait()
            try:
                await review_service.create_review(
                    session,
                    event_id=event_id,
                    current_user=attendee_user,
                    payload=ReviewCreate(rating=5, comment=f"Concurrent review #{idx}"),
                )
                return ("created", 201)
            except HTTPException as exc:
                return ("conflict", exc.status_code)

    try:
        results = await asyncio.gather(*(attempt_review(i) for i in range(5)))
    finally:
        await engine.dispose()

    created = [r for r in results if r[0] == "created"]
    conflicts = [r for r in results if r[0] == "conflict"]
    assert len(created) == 1
    assert len(conflicts) == 4
    assert all(code == 409 for _, code in conflicts)

    active_count = int(
        (
            await db_session.execute(
                select(func.count(Review.id)).where(
                    Review.event_id == event_id,
                    Review.user_id == user_id,
                    Review.parent_id.is_(None),
                    Review.deleted_at.is_(None),
                )
            )
        ).scalar_one()
    )
    assert active_count == 1


def test_parse_mentions_caps_at_ten() -> None:
    """parse_mentions returns at most 10 unique mention tokens."""
    comment = " ".join(f"@user{i}" for i in range(15))
    mentions = parse_mentions(comment)
    assert len(mentions) == 10
    assert mentions == [f"user{i}" for i in range(10)]


@pytest.mark.asyncio
async def test_soft_deleted_event_blocks_review_edit_and_delete(
    client: AsyncClient,
    db_session: AsyncSession,
    attendee_user: User,
    make_review_event: Any,
    make_booking: Any,
) -> None:
    """Reviews belonging to a soft-deleted event return 404 on PATCH and DELETE."""
    event = await make_review_event()
    await make_booking(user=attendee_user, event=event, status=BookingStatus.CONFIRMED)
    created = await client.post(
        f"/api/v1/events/{event.id}/reviews",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
        json={"rating": 4, "comment": "Great event"},
    )
    assert created.status_code == 201
    review_id = created.json()["id"]

    event.deleted_at = datetime.now(UTC)
    await db_session.commit()

    patch_resp = await client.patch(
        f"/api/v1/reviews/{review_id}",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
        json={"comment": "Edited after event delete"},
    )
    assert patch_resp.status_code == 404

    del_resp = await client.delete(
        f"/api/v1/reviews/{review_id}",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
    )
    assert del_resp.status_code == 404


@pytest.mark.asyncio
async def test_list_reviews_exposes_viewer_eligibility_across_pages(
    client: AsyncClient,
    attendee_user: User,
    second_attendee_user: User,
    organizer_user: User,
    make_review_event: Any,
    make_booking: Any,
) -> None:
    """GET /events/{id}/reviews returns viewer_can_review and viewer_has_reviewed accurately."""
    event = await make_review_event(status=EventStatus.PUBLISHED)
    await make_booking(user=attendee_user, event=event, status=BookingStatus.CONFIRMED)

    # Anonymous viewer -> both False
    anon = await client.get(f"/api/v1/events/{event.id}/reviews")
    assert anon.status_code == 200
    assert anon.json()["viewer_can_review"] is False
    assert anon.json()["viewer_has_reviewed"] is False

    # User without booking -> both False
    no_booking = await client.get(
        f"/api/v1/events/{event.id}/reviews",
        headers=second_attendee_user.headers,  # type: ignore[attr-defined]
    )
    assert no_booking.status_code == 200
    assert no_booking.json()["viewer_can_review"] is False
    assert no_booking.json()["viewer_has_reviewed"] is False

    # Confirmed attendee before reviewing -> can_review=True, has_reviewed=False
    can_review = await client.get(
        f"/api/v1/events/{event.id}/reviews",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
    )
    assert can_review.status_code == 200
    assert can_review.json()["viewer_can_review"] is True
    assert can_review.json()["viewer_has_reviewed"] is False

    # After reviewing (and another review pushes it off page 1), flags stay accurate on page 1
    await client.post(
        f"/api/v1/events/{event.id}/reviews",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
        json={"rating": 5, "comment": "First review"},
    )
    await make_booking(user=second_attendee_user, event=event, status=BookingStatus.CONFIRMED)
    await client.post(
        f"/api/v1/events/{event.id}/reviews",
        headers=second_attendee_user.headers,  # type: ignore[attr-defined]
        json={"rating": 4, "comment": "Newer review"},
    )

    page1_for_first = await client.get(
        f"/api/v1/events/{event.id}/reviews?page=1&size=1",
        headers=attendee_user.headers,  # type: ignore[attr-defined]
    )
    assert page1_for_first.status_code == 200
    assert page1_for_first.json()["items"][0]["user_id"] == str(second_attendee_user.id)
    assert page1_for_first.json()["viewer_can_review"] is False
    assert page1_for_first.json()["viewer_has_reviewed"] is True
