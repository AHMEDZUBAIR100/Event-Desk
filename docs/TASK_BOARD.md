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
| **TASK-010** | Day 5: Dashboards, CI integration & full test audit | All | `IN_PROGRESS` | TASK-009 |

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

## Day 5 Part A Verification (Organizer Dashboard, Admin Area, Recharts Stats & Role Protection)

- Backend (`app/events`, `app/bookings`): added organizer/admin `GET /api/v1/events/mine` (with `tickets_sold`, `revenue`, `bookings_count`), `GET /api/v1/events/stats` (KPI totals, `revenue_by_event`, `sales_over_time`), and `GET /api/v1/events/{id}/bookings` (with `owner` / `admin` RBAC + IDOR check).
- Frontend: added `recharts` analytics (`StatsCharts`), `/dashboard` (`OrganizerDashboard`, `EventFormDialog`, `EventBookingsDialog`), `/admin` (`AdminDashboard` with Users role/activation controls, Audit Logs filters, and Platform Stats), role-guarded `middleware.ts` via `eventdesk_role` HttpOnly cookie, and role-gated navbar links.
- Verification: `cd frontend && npm run lint && npm run typecheck && npm run build` → **passed** (`0` lint errors/warnings, static/server build exited `0`); `cd backend && .venv/bin/ruff check . && .venv/bin/ruff format --check . && .venv/bin/python -m pytest -v` → **191 passed in 83.80s** (`106 files already formatted`).

## Day 5 Part B Verification (Frontend UX & Accessibility Polish)

- Fixed all 16 audited frontend UX issues across global styles, navigation, catalogue, event detail, reviews, bookings, notifications, organizer dashboard, and admin area while strictly preserving the monochrome design system:
  - Dark mode & charts: added explicit `color-scheme: light` / `color-scheme: dark` in `frontend/app/globals.css`, differentiated monochrome `destructive` button variant in `frontend/components/ui/button.tsx`, and added `minWidth={0} minHeight={260}` + `fillOpacity={0.18}` on `StatsCharts`.
  - Accessibility: added skip-to-main-content link + `#main-content` target in `frontend/app/layout.tsx`, roving `tabIndex` + Arrow/Home/End keyboard navigation on `StarRatingSelector`, `aria-invalid` + `aria-describedby` + `role="alert"` on validated forms/inputs, `focus-within` card focus ring in `EventCard`, semantic `<fieldset>/<legend>` for tags, `<caption className="sr-only">` + `scope="col"` on admin tables, `aria-label` on pagination `<nav>` elements, `aria-current="page"` on nav links, and enlarged reply touch targets.
  - Loading/error/empty states & responsive layout: taxonomy loading/error retry states in `CatalogueFilterBar` and `EventFormDialog`, error toasts + dropdown retry in `NotificationBell`, anonymous sign-in prompts on `/bookings` & `/notifications`, 409/duplicate-review state in `EventReviews`, sticky booking panel + `app/events/[id]/loading.tsx` + `text-page-title` alignment on `EventDetail`, shared `FilterPills` component + standardized `py-14` empty states, stacked mobile card views for admin Users and Audit Logs panels, flat mobile drawer auth footer in `SiteHeader`, and `grid-cols-2 sm:grid-cols-3` metric wrapping on `OrganizerDashboard`.
- Verification: `cd frontend && npm run lint && npm run typecheck && npm run build` → **passed** (`0` ESLint errors/warnings, `tsc --noEmit` exited `0`, Next.js `15.5.29` build exited `0` across all 15 static/dynamic pages).

## Full-Stack Frontend ↔ Backend Integration Verification

- Closed integration edge cases and synced live environment configuration:
  - Added `queryClient.clear()` in `frontend/lib/auth/auth-provider.tsx` across `login`, `logout`, and session-expiry resets so TanStack Query cache never leaks across account switches.
  - Synced `eventdesk_role` alongside `eventdesk_refresh` on failed rotated logout retries in `frontend/app/api/auth/logout/route.ts`.
  - Preserved `?next=` destination safely across unauthenticated middleware redirects to `/login` (`frontend/middleware.ts` + `frontend/components/auth/login-form.tsx`).
  - Regenerated `frontend/types/api.ts` directly from live FastAPI `http://localhost:8000/api/v1/openapi.json` via `npm run generate:api`, documented `NEXT_PUBLIC_WS_URL` in `frontend/.env.example`, created gitignored `frontend/.env.local`, and updated `frontend/README.md` & `REQUIREMENTS.md`.
  - Added role-cookie assertions to `frontend/scripts/verify-auth-flow.mjs` and created full-stack live verifier `scripts/verify_fullstack_e2e.py`.
- Live verification (against running FastAPI `uvicorn`, Celery solo worker, Next.js production server, Docker Postgres 16, Redis 7, and Mailpit):
  - `cd frontend && npm run lint && npm run typecheck && npm run build` → **passed** (`0` errors/warnings).
  - `cd frontend && npm run verify:auth` → **7/7 checks passed** (verifying `eventdesk_refresh` + `eventdesk_role` `HttpOnly`/`Secure`/`SameSite=Lax` flags, token rotation, reuse rejection, expired-access logout fallback, and post-logout rejection).
  - `backend/.venv/bin/python scripts/verify_fullstack_e2e.py` → **11/11 checks passed** (health/readiness, Next.js SSR + anonymous `?next=` redirects, BFF auth, role middleware gates for attendee/organizer/admin, event draft/publish/search/detail via `/api/v1` proxy, booking + live `/ws/events/{id}` + live Celery → Redis → `/ws/notifications` push, reviews + replies, notifications mark-read, organizer `/events/mine` + `/events/stats` + `/events/{id}/bookings`, admin `/admin/users` + `/audit-logs`, and cancellation live WebSocket ticket release).



