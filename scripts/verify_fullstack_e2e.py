#!/usr/bin/env python3
"""Live end-to-end integration verifier for EventDesk (Next.js + FastAPI + Celery + Redis + Postgres).

Requires:
  - FastAPI backend running (default BACKEND_URL=http://localhost:8000)
  - Celery worker running against the configured Redis broker
  - Next.js server running (default FRONTEND_URL=http://localhost:3000)
  - Docker Postgres container (`eventdesk-postgres`) for admin role promotion & cleanup
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
import json
import os
import subprocess
import sys
from urllib.parse import parse_qs, urlparse
import uuid

import httpx
import websockets

FRONTEND_URL = os.environ.get("FRONTEND_URL", "http://localhost:3000").rstrip("/")
BACKEND_URL = os.environ.get("BACKEND_URL", "http://localhost:8000").rstrip("/")
WS_URL = os.environ.get("WS_URL", "ws://localhost:8000").rstrip("/")
POSTGRES_CONTAINER = os.environ.get("POSTGRES_CONTAINER", "eventdesk-postgres")
POSTGRES_USER = os.environ.get("POSTGRES_USER", "eventdesk")
POSTGRES_DB = os.environ.get("POSTGRES_DB", "eventdesk_db")

PASSWORD = "VerifyE2EPass123!"


def psql(sql: str) -> str:
    result = subprocess.run(
        [
            "docker",
            "exec",
            POSTGRES_CONTAINER,
            "psql",
            "-U",
            POSTGRES_USER,
            "-d",
            POSTGRES_DB,
            "-tAc",
            sql,
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


def cleanup_users(emails: list[str]) -> None:
    quoted = ", ".join(f"'{e.replace(chr(39), chr(39) * 2)}'" for e in emails)
    sql = f"""
    WITH target_users AS (
        SELECT id FROM users WHERE email IN ({quoted})
    )
    DELETE FROM notifications WHERE user_id IN (SELECT id FROM target_users);
    WITH target_users AS (
        SELECT id FROM users WHERE email IN ({quoted})
    ),
    target_events AS (
        SELECT id FROM events WHERE organizer_id IN (SELECT id FROM target_users)
    )
    DELETE FROM reviews WHERE user_id IN (SELECT id FROM target_users) OR event_id IN (SELECT id FROM target_events);
    WITH target_users AS (
        SELECT id FROM users WHERE email IN ({quoted})
    ),
    target_events AS (
        SELECT id FROM events WHERE organizer_id IN (SELECT id FROM target_users)
    )
    DELETE FROM bookings WHERE user_id IN (SELECT id FROM target_users) OR event_id IN (SELECT id FROM target_events);
    WITH target_users AS (
        SELECT id FROM users WHERE email IN ({quoted})
    ),
    target_events AS (
        SELECT id FROM events WHERE organizer_id IN (SELECT id FROM target_users)
    )
    DELETE FROM event_tags WHERE event_id IN (SELECT id FROM target_events);
    WITH target_users AS (
        SELECT id FROM users WHERE email IN ({quoted})
    ),
    target_events AS (
        SELECT id FROM events WHERE organizer_id IN (SELECT id FROM target_users)
    )
    DELETE FROM audit_logs WHERE actor_id IN (SELECT id FROM target_users)
       OR entity_id::text IN (SELECT id::text FROM target_users)
       OR entity_id::text IN (SELECT id::text FROM target_events);
    WITH target_users AS (
        SELECT id FROM users WHERE email IN ({quoted})
    ),
    target_events AS (
        SELECT id FROM events WHERE organizer_id IN (SELECT id FROM target_users)
    )
    DELETE FROM events WHERE id IN (SELECT id FROM target_events);
    WITH target_users AS (
        SELECT id FROM users WHERE email IN ({quoted})
    )
    DELETE FROM refresh_tokens WHERE user_id IN (SELECT id FROM target_users);
    DELETE FROM users WHERE email IN ({quoted});
    """
    psql(sql)


async def wait_for_ws_event(
    ws: websockets.ClientConnection,
    predicate,
    timeout: float = 10.0,
    description: str = "WebSocket message",
) -> dict:
    deadline = asyncio.get_running_loop().time() + timeout
    while True:
        remaining = deadline - asyncio.get_running_loop().time()
        if remaining <= 0:
            raise AssertionError(f"Timed out waiting for {description}")
        raw = await asyncio.wait_for(ws.recv(), timeout=remaining)
        if raw == "pong":
            continue
        payload = json.loads(raw)
        if predicate(payload):
            return payload


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def run() -> None:
    suffix = uuid.uuid4().hex[:8]
    attendee_email = f"e2e_attendee_{suffix}@example.com"
    organizer_email = f"e2e_organizer_{suffix}@example.com"
    admin_email = f"e2e_admin_{suffix}@example.com"
    all_emails = [attendee_email, organizer_email, admin_email]

    passed: list[str] = []

    def ok(label: str) -> None:
        passed.append(label)
        print(f"  PASS  {label}")

    print("Running full-stack live E2E verification:")
    print(f"  frontend: {FRONTEND_URL}")
    print(f"  backend:  {BACKEND_URL}")
    print(f"  ws:       {WS_URL}")

    try:
        cleanup_users(all_emails)

        async with httpx.AsyncClient(timeout=15.0) as client:
            # 1. Backend health & readiness
            r_health = await client.get(f"{BACKEND_URL}/health")
            assert r_health.status_code == 200, f"/health returned {r_health.status_code}"
            r_ready = await client.get(f"{BACKEND_URL}/health/ready")
            assert r_ready.status_code == 200, f"/health/ready returned {r_ready.status_code}: {r_ready.text}"
            ready_data = r_ready.json()
            assert ready_data.get("database") == "ok" and ready_data.get("redis") == "ok", ready_data
            ok("backend /health and /health/ready (Postgres + Redis ok)")

            # 2. Next.js SSR & anonymous middleware redirects
            for public_path in ("/events", "/login", "/register"):
                resp = await client.get(f"{FRONTEND_URL}{public_path}")
                assert resp.status_code == 200, f"GET {public_path} returned {resp.status_code}"

            for protected_path in ("/bookings", "/notifications", "/dashboard", "/admin"):
                resp = await client.get(f"{FRONTEND_URL}{protected_path}", follow_redirects=False)
                assert resp.status_code in (307, 308), f"Anonymous {protected_path} returned {resp.status_code}"
                loc = resp.headers.get("location", "")
                parsed_loc = urlparse(loc)
                qs = parse_qs(parsed_loc.query)
                assert parsed_loc.path == "/login" and qs.get("next") == [protected_path], (
                    f"Unexpected redirect for {protected_path}: {loc}"
                )
            ok("Next.js SSR public pages and anonymous middleware ?next= redirects")

            # 3. Register users via Next.js /api/v1 proxy & login via Next.js /api/auth/login BFF
            for email, full_name, role in (
                (attendee_email, "E2E Attendee", "attendee"),
                (organizer_email, "E2E Organizer", "organizer"),
                (admin_email, "E2E Admin", "attendee"),
            ):
                reg = await client.post(
                    f"{FRONTEND_URL}/api/v1/auth/register",
                    json={
                        "email": email,
                        "password": PASSWORD,
                        "full_name": full_name,
                        "role": role,
                    },
                )
                assert reg.status_code == 201, f"Register {email} failed: {reg.status_code} {reg.text}"

            escaped_admin = admin_email.replace("'", "''")
            psql(f"UPDATE users SET role = 'admin' WHERE email = '{escaped_admin}';")

            sessions: dict[str, dict] = {}
            for key, email in (
                ("attendee", attendee_email),
                ("organizer", organizer_email),
                ("admin", admin_email),
            ):
                login_resp = await client.post(
                    f"{FRONTEND_URL}/api/auth/login",
                    headers={
                        "X-Requested-With": "EventDesk",
                        "Origin": FRONTEND_URL,
                    },
                    json={"email": email, "password": PASSWORD},
                )
                assert login_resp.status_code == 200, f"BFF login {key} failed: {login_resp.status_code} {login_resp.text}"
                body = login_resp.json()
                assert "refresh_token" not in body
                cookies = {
                    "eventdesk_refresh": login_resp.cookies.get("eventdesk_refresh", ""),
                    "eventdesk_role": login_resp.cookies.get("eventdesk_role", ""),
                }
                assert cookies["eventdesk_refresh"], f"{key}: missing eventdesk_refresh cookie"
                assert cookies["eventdesk_role"] == body["user"]["role"], f"{key}: wrong role cookie {cookies['eventdesk_role']}"
                sessions[key] = {
                    "token": body["access_token"],
                    "user": body["user"],
                    "cookies": cookies,
                }
            ok("register via proxy and login via BFF (/api/auth/login)")

            # 4. Role middleware checks
            middleware_matrix = [
                ("attendee", "/bookings", 200, None),
                ("attendee", "/notifications", 200, None),
                ("attendee", "/dashboard", 307, "/events"),
                ("attendee", "/admin", 307, "/events"),
                ("organizer", "/dashboard", 200, None),
                ("organizer", "/admin", 307, "/events"),
                ("admin", "/dashboard", 200, None),
                ("admin", "/admin", 200, None),
            ]
            for role_key, path, expected_status, expected_loc_suffix in middleware_matrix:
                resp = await client.get(
                    f"{FRONTEND_URL}{path}",
                    cookies=sessions[role_key]["cookies"],
                    follow_redirects=False,
                )
                assert resp.status_code == expected_status, (
                    f"{role_key} GET {path}: expected {expected_status}, got {resp.status_code}"
                )
                if expected_loc_suffix:
                    assert resp.headers.get("location", "").endswith(expected_loc_suffix), (
                        f"{role_key} GET {path}: expected redirect to {expected_loc_suffix}, got {resp.headers.get('location')}"
                    )
            ok("role-based Next.js middleware gates (/bookings, /notifications, /dashboard, /admin)")

            # 5. Taxonomy & Event lifecycle via Next.js proxy
            cats = await client.get(f"{FRONTEND_URL}/api/v1/categories")
            tags = await client.get(f"{FRONTEND_URL}/api/v1/tags")
            assert cats.status_code == 200 and tags.status_code == 200

            starts_at = (datetime.now(UTC) + timedelta(days=7)).isoformat()
            create_ev = await client.post(
                f"{FRONTEND_URL}/api/v1/events",
                headers=auth_headers(sessions["organizer"]["token"]),
                json={
                    "title": f"E2E Live Concert {suffix}",
                    "description": "End-to-end live integration verification event.",
                    "venue": "Main Hall",
                    "starts_at": starts_at,
                    "price": "45.00",
                    "total_tickets": 10,
                    "status": "draft",
                },
            )
            assert create_ev.status_code == 201, f"Create event failed: {create_ev.status_code} {create_ev.text}"
            event_id = create_ev.json()["id"]

            pub_ev = await client.patch(
                f"{FRONTEND_URL}/api/v1/events/{event_id}",
                headers=auth_headers(sessions["organizer"]["token"]),
                json={"status": "published"},
            )
            assert pub_ev.status_code == 200 and pub_ev.json()["status"] == "published"

            list_ev = await client.get(f"{FRONTEND_URL}/api/v1/events", params={"search": suffix})
            assert list_ev.status_code == 200 and list_ev.json()["total"] == 1
            detail_ev = await client.get(f"{FRONTEND_URL}/api/v1/events/{event_id}")
            assert detail_ev.status_code == 200 and detail_ev.json()["tickets_available"] == 10
            ok("event draft creation, publish, catalogue search, and detail via /api/v1 proxy")

            # 6. Connect live WebSockets (/ws/events/{id} and /ws/notifications with first-message auth)
            event_ws_url = f"{WS_URL}/ws/events/{event_id}"
            notif_ws_url = f"{WS_URL}/ws/notifications"

            async with (
                websockets.connect(event_ws_url) as event_ws,
                websockets.connect(notif_ws_url) as notif_ws,
            ):
                await notif_ws.send(
                    json.dumps({"type": "auth", "token": sessions["attendee"]["token"]})
                )
                # 7. Attendee books 2 tickets -> triggers live event WS + Celery notification -> notification WS
                book_resp = await client.post(
                    f"{FRONTEND_URL}/api/v1/events/{event_id}/bookings",
                    headers=auth_headers(sessions["attendee"]["token"]),
                    json={"quantity": 2},
                )
                assert book_resp.status_code == 201, f"Booking failed: {book_resp.status_code} {book_resp.text}"
                booking = book_resp.json()
                assert booking["quantity"] == 2 and booking["status"] == "confirmed"
                booking_id = booking["id"]

                ev_msg = await wait_for_ws_event(
                    event_ws,
                    lambda m: m.get("type") == "tickets_available" and m.get("tickets_available") == 8,
                    timeout=5.0,
                    description="tickets_available=8 on /ws/events/{id}",
                )
                assert ev_msg["tickets_available"] == 8

                notif_msg = await wait_for_ws_event(
                    notif_ws,
                    lambda m: m.get("type") == "booking_confirmed"
                    and m.get("data", {}).get("event_id") == event_id,
                    timeout=10.0,
                    description="booking_confirmed on /ws/notifications",
                )
                assert notif_msg["type"] == "booking_confirmed"
                ok("booking commits + live /ws/events/{id} update + Celery->Redis->/ws/notifications push")

                # 8. My Bookings
                my_bookings = await client.get(
                    f"{FRONTEND_URL}/api/v1/bookings/me",
                    headers=auth_headers(sessions["attendee"]["token"]),
                )
                assert my_bookings.status_code == 200
                assert any(b["id"] == booking_id for b in my_bookings.json()["items"])

                # 9. Reviews + one-level Reply
                rev_resp = await client.post(
                    f"{FRONTEND_URL}/api/v1/events/{event_id}/reviews",
                    headers=auth_headers(sessions["attendee"]["token"]),
                    json={"rating": 5, "comment": "Seamless integration!"},
                )
                assert rev_resp.status_code == 201, f"Create review failed: {rev_resp.status_code} {rev_resp.text}"
                review_id = rev_resp.json()["id"]

                reply_resp = await client.post(
                    f"{FRONTEND_URL}/api/v1/reviews/{review_id}/replies",
                    headers=auth_headers(sessions["organizer"]["token"]),
                    json={"comment": "Thanks for attending!"},
                )
                assert reply_resp.status_code == 201, f"Reply failed: {reply_resp.status_code} {reply_resp.text}"

                reply_notif = await wait_for_ws_event(
                    notif_ws,
                    lambda m: m.get("type") == "new_review",
                    timeout=10.0,
                    description="new_review reply notification on /ws/notifications",
                )
                assert reply_notif["type"] == "new_review"

                rev_list = await client.get(f"{FRONTEND_URL}/api/v1/events/{event_id}/reviews")
                assert rev_list.status_code == 200
                rev_items = rev_list.json()["items"]
                assert len(rev_items) == 1 and len(rev_items[0]["replies"]) == 1
                ok("bookings list, review create, organizer reply, and public reviews read")

                # 10. Notifications list, unread count, mark read
                notifs = await client.get(
                    f"{FRONTEND_URL}/api/v1/notifications",
                    headers=auth_headers(sessions["attendee"]["token"]),
                )
                assert notifs.status_code == 200 and notifs.json()["total"] >= 1
                notif_id = notifs.json()["items"][0]["id"]

                unread_before = await client.get(
                    f"{FRONTEND_URL}/api/v1/notifications/unread-count",
                    headers=auth_headers(sessions["attendee"]["token"]),
                )
                assert unread_before.status_code == 200 and unread_before.json()["unread_count"] >= 1

                mark_read = await client.patch(
                    f"{FRONTEND_URL}/api/v1/notifications/{notif_id}/read",
                    headers=auth_headers(sessions["attendee"]["token"]),
                )
                assert mark_read.status_code == 200 and mark_read.json()["is_read"] is True

                unread_after = await client.get(
                    f"{FRONTEND_URL}/api/v1/notifications/unread-count",
                    headers=auth_headers(sessions["attendee"]["token"]),
                )
                assert unread_after.json()["unread_count"] < unread_before.json()["unread_count"]
                ok("notifications list, unread count, and mark-read persistence")

                # 11. Organizer Dashboard (/events/mine, /events/stats, /events/{id}/bookings)
                mine = await client.get(
                    f"{FRONTEND_URL}/api/v1/events/mine",
                    headers=auth_headers(sessions["organizer"]["token"]),
                )
                assert mine.status_code == 200
                assert any(ev["id"] == event_id and ev["tickets_sold"] == 2 for ev in mine.json()["items"])

                stats = await client.get(
                    f"{FRONTEND_URL}/api/v1/events/stats",
                    headers=auth_headers(sessions["organizer"]["token"]),
                )
                assert stats.status_code == 200 and stats.json()["total_tickets_sold"] >= 2

                ev_bookings = await client.get(
                    f"{FRONTEND_URL}/api/v1/events/{event_id}/bookings",
                    headers=auth_headers(sessions["organizer"]["token"]),
                )
                assert ev_bookings.status_code == 200
                assert any(b["id"] == booking_id for b in ev_bookings.json()["items"])
                ok("organizer /events/mine, /events/stats, and /events/{id}/bookings")

                # 12. Admin Users + Audit Logs
                admin_users = await client.get(
                    f"{FRONTEND_URL}/api/v1/admin/users",
                    headers=auth_headers(sessions["admin"]["token"]),
                )
                assert admin_users.status_code == 200

                patch_user = await client.patch(
                    f"{FRONTEND_URL}/api/v1/admin/users/{sessions['attendee']['user']['id']}",
                    headers=auth_headers(sessions["admin"]["token"]),
                    json={"role": "organizer"},
                )
                assert patch_user.status_code == 200 and patch_user.json()["role"] == "organizer"

                restore_user = await client.patch(
                    f"{FRONTEND_URL}/api/v1/admin/users/{sessions['attendee']['user']['id']}",
                    headers=auth_headers(sessions["admin"]["token"]),
                    json={"role": "attendee"},
                )
                assert restore_user.status_code == 200 and restore_user.json()["role"] == "attendee"

                audit_logs = await client.get(
                    f"{FRONTEND_URL}/api/v1/audit-logs",
                    headers=auth_headers(sessions["admin"]["token"]),
                    params={"size": 50},
                )
                assert audit_logs.status_code == 200
                actions = {entry["action"] for entry in audit_logs.json()["items"]}
                for expected_action in ("EVENT_CREATE", "BOOKING_CREATE", "ADMIN_UPDATE_USER"):
                    assert expected_action in actions, f"Missing {expected_action} in audit logs: {actions}"
                ok("admin /admin/users role update and /audit-logs trail")

                # 13. Cancel booking -> live /ws/events/{id} broadcast back to 10 tickets
                cancel_resp = await client.delete(
                    f"{FRONTEND_URL}/api/v1/bookings/{booking_id}",
                    headers=auth_headers(sessions["attendee"]["token"]),
                )
                assert cancel_resp.status_code == 200 and cancel_resp.json()["status"] == "cancelled"

                cancel_ws_msg = await wait_for_ws_event(
                    event_ws,
                    lambda m: m.get("type") == "tickets_available" and m.get("tickets_available") == 10,
                    timeout=5.0,
                    description="tickets_available=10 on /ws/events/{id} after cancellation",
                )
                assert cancel_ws_msg["tickets_available"] == 10
                ok("booking cancellation and live /ws/events/{id} ticket release broadcast")

        print(f"\nAll {len(passed)} full-stack integration checks passed.")
    finally:
        try:
            cleanup_users(all_emails)
        except Exception as exc:
            print(f"Warning: cleanup failed: {exc}", file=sys.stderr)


if __name__ == "__main__":
    asyncio.run(run())
