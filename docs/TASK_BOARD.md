# EventDesk Task Board

## Status Categories: `TODO`, `IN_PROGRESS`, `IN_REVIEW`, `DONE`

| Task ID | Title | Assigned Agent | Status | Dependencies |
| :--- | :--- | :--- | :--- | :--- |
| **TASK-001** | Day 0: Repository skeleton, documentation & Docker Compose | Lead / Orchestrator | `DONE` | None |
| **TASK-002** | Day 1: User & Auth schema with Alembic migration | Database Agent | `DONE` | TASK-001 |
| **TASK-003** | Day 1: Auth endpoints (register, login, refresh, logout, me) | Backend Agent | `DONE` | TASK-002 |
| **TASK-004** | Day 1: Frontend base scaffold & auth pages | Frontend Agent | `DONE` | TASK-003 |
| **TASK-005** | Day 2: Events schema & endpoints (CRUD, listing, filter) | Database + Backend | `DONE` | TASK-003 |
| **TASK-006** | Day 2: Frontend event catalogue & detail view | Frontend Agent | `DONE` | TASK-005 |
| **TASK-007** | Day 3: Booking & Cancellation service with row locking | Backend + Database | `DONE` | TASK-005 |
| **TASK-008** | Day 3: Concurrency proof test (50 concurrent requests) | Backend Agent | `DONE` | TASK-007 |
| **TASK-009** | Day 4: Reviews, WebSockets & Celery background tasks | Backend + Frontend | `IN_PROGRESS` | TASK-007 |
| **TASK-010** | Day 5: Dashboards, CI integration & full test audit | All | `TODO` | TASK-009 |

## Verification evidence (2026-11-13)

- Backend: `cd backend && .venv/bin/python -m pytest -q` → **121 passed**.
- Frontend: `cd frontend && npm run lint && npm run typecheck && npm run build` → **passed**.
- Frontend smoke test: `/events`, `/login`, `/register`, and `/events/{id}` returned `200`; `/bookings` redirected to `/login`; `/api/v1/events` proxied to FastAPI with `200`.
- Frontend foundation follows `docs/PROPOSAL.md` (neutral palette, Inter, light/dark mode, responsive catalogue/detail/auth views).

## Auth hardening verification (2026-11-14)

- Backend: `cd backend && .venv/bin/python -m pytest -q` → **122 passed** (includes expired-access logout fallback test).
- Frontend: `cd frontend && npm run lint && npm run typecheck && npm run build` → **passed**.
- BFF lifecycle: `cd frontend && npm run verify:auth` → **7/7 checks passed**:
  - login returns access token + HttpOnly/Secure/SameSite=Lax refresh cookie with no `refresh_token` in JSON;
  - session restore rotates the cookie and invalidates the previous token;
  - refresh rotates again and the previous token is rejected;
  - a revoked refresh token cannot be reused;
  - logout with a valid access token revokes server-side;
  - logout with an expired access token rotates first, then revokes the rotated token;
  - post-logout session restore and refresh are rejected.
- Logout failure handling (manual check with backend stopped after login): `POST /api/auth/logout` returned **503** with `{"detail":"Logout could not be completed. Please try again."}`, emitted **no clearing `Set-Cookie`**, and the refresh token remained usable (`200`) once the backend restarted. Retrying the backend logout then returned `204`.
- Access tokens are memory-only in the browser; refresh tokens are server-side HttpOnly cookies.
- Error alert tokens are monochrome (`--destructive` follows foreground/background in both themes); error states no longer introduce red.

## Day 0–2 Closeout Verification (2026-12-01)

- Docker Compose: `docker compose ps` → `eventdesk-postgres`, `eventdesk-redis`, `eventdesk-mailpit` healthy; `eventdesk-pgadmin` up.
- Backend lint/format/migrations: `cd backend && .venv/bin/ruff check . && .venv/bin/ruff format --check . && .venv/bin/alembic current` → **passed** (`62 files already formatted`, head `3b5621043735`).
- Backend tests: `cd backend && .venv/bin/python -m pytest -q` → **137 passed** (includes Day 1 password complexity rules listing missing requirements and Day 2 `PATCH /users/me` profile + password updates).
- Frontend API types: regenerated `frontend/types/api.ts` via `openapi-typescript` from FastAPI's OpenAPI schema.
- Frontend checks: `cd frontend && npm run lint && npm run typecheck && npm run build` → **passed**.
- Protected routes in `frontend/middleware.ts` cover `/bookings`, `/notifications`, `/dashboard`, and `/admin`.
- Ready to begin **Day 3 (`TASK-007` & `TASK-008`)**.

## Day 3 Verification (2026-12-01)

- Backend lint & format: `cd backend && .venv/bin/ruff check . && .venv/bin/ruff format --check .` → **passed** (`71 files already formatted`).
- Backend full test suite: `cd backend && .venv/bin/python -m pytest -q` → **154 passed in 60.03s**, including `tests/test_bookings/` (17 tests):
  - `test_50_concurrent_bookings_never_oversell` (50 concurrent Postgres sessions behind `asyncio.Barrier(50)` for 10 tickets → 10 succeed, 40 return `409`, `tickets_available == 0`, confirmed sum == 10, 10 `BOOKING_CREATE` audit rows).
  - `test_concurrent_book_and_cancel_keeps_inventory_consistent` (5 concurrent cancellations + 15 concurrent bookings → zero deadlocks, exact ticket conservation).
  - `test_concurrent_double_cancel_restores_tickets_once` (10 concurrent cancellations of the same booking → tickets restored once, 1 `BOOKING_CANCEL` audit row).
  - `test_booking_rollback_on_mid_transaction_failure` (mid-transaction error → full rollback of inventory/booking/audit and zero post-commit hook calls).
- Frontend API types: regenerated `frontend/types/api.ts` from FastAPI OpenAPI schema (`openapi-typescript`).
- Frontend checks: `cd frontend && npm run lint && npm run typecheck && npm run build` → **passed** (`/events/[id]` interactive booking panel + `/bookings` page with status filters, pagination, and cancel confirmation dialog).
- Ready to begin **Day 4 (`TASK-009`)**.

## Day 4 Tasks 1–2 Verification (`app/reviews`, `app/notifications`, `app/tasks`)

- Alembic migrations: `002_reviews_soft_delete_and_constraints` (`b7d67ce97c86`) and `003_notifications_day4_types` (`291ea1947a2d`, head).
- Backend lint & format: `cd backend && .venv/bin/ruff check . && .venv/bin/ruff format --check .` → **passed** (`94 files already formatted`).
- Backend full test suite: `cd backend && .venv/bin/python -m pytest -v` → **174 passed in 69.78s** (all prior 154 Day 0–3 tests + 12 new `tests/test_reviews/` tests + 8 new `tests/test_notifications/` tests with Celery eager mode).
- `app/reviews`: confirmed-booking gate, 1–5 rating check, partial unique index for one active review per user per event, one-level replies (organizer/admin only, no reply-to-reply), author/admin edit & soft-delete (cascading to replies), `@mention` parser & active-user resolver, audit logs.
- `app/notifications` & `app/tasks`: `create_notification()` service, Celery tasks (`deliver_notification_task`, `notify_event_cancelled_task`) with SMTP delivery helper, paginated list with `type`/`is_read` filters, read/unread/read-all/unread-count endpoints, post-commit wiring across bookings (`booking_confirmed`), event cancellations (`event_cancelled`), and reviews (`new_review`, `mention`).

## Day 4 Tasks 3–5 Verification (WebSockets, Audit Logs & Live Frontend UI)

- `app/realtime`: `/ws/events/{id}` and `/ws/notifications?token=<access_token>` backed by Redis pub/sub (`eventdesk:events:{id}` & `eventdesk:notifications:{user_id}`), wired into booking/cancellation/capacity hooks and Celery `deliver_notification_task`.
- `app/audit`: admin-only `GET /api/v1/audit-logs` with pagination and `actor_id`, `action`, `entity_type`, `date_from`, `date_to` filters; verified end-to-end audit rows for `EVENT_CREATE`, `EVENT_CANCEL`, `ADMIN_UPDATE_USER` (role change), `BOOKING_CREATE`, and `BOOKING_CANCEL`.
- `frontend`: regenerated `types/api.ts`, added `useWebSocket` hook with exponential-backoff reconnect + keepalive, live ticket counter animation and reviews section (stars, replies, edit/delete, `@mentions`) on `/events/[id]`, live navbar `NotificationBell` dropdown, and `/notifications` page with type/unread filters.
- Verification: `cd backend && .venv/bin/ruff check . && .venv/bin/ruff format --check . && .venv/bin/python -m pytest -v` → **179 passed in 70.01s** (`105 files already formatted`); `cd frontend && npm run lint && npm run typecheck && npm run build` → **passed** (`0` lint errors/warnings, Next.js build exited `0` with `/notifications` and `/events/[id]`).

## Day 4 Full Review & Hardening Verification

- Fixed WebSocket DB connection pool exhaustion (`get_ws_db_session()` closes immediately after handshake), draft-event WS probing (`status != draft`), Redis stream failure/cleanup handling (`asyncio.wait` + `WS_1011_INTERNAL_ERROR`), review draft-event check and mention-alias edit deduplication, frontend `useWebSocket` code `1008` stop-retry, `event_cancelled` notification links (`/bookings`), per-row toggle disable state, and trailing-punctuation mention highlighting.
- Added 10 new edge-case, concurrency, and E2E tests (5-concurrent duplicate review race test, dual-channel `/ws/events/{id}` + `/ws/notifications` booking E2E test, DB-session-closed-before-streaming test, Redis subscribe error test, capacity-update broadcast test, deactivated/admin-IDOR/soft-deleted-booking notification tests, organizer self-review & mention-alias edit dedup test, review audit lifecycle & null-actor system log test).
- Final verification: `cd backend && .venv/bin/alembic current && .venv/bin/ruff check . && .venv/bin/ruff format --check . && .venv/bin/python -m pytest -v` → **189 passed in 81.79s** (`291ea1947a2d (head)`, `105 files already formatted`); `cd frontend && npm run lint && npm run typecheck && npm run build` → **passed** (`0` errors/warnings).

