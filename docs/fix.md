# Task: Remediate All 26 Findings From the EventDesk End-to-End Code & Architecture Review

    You are fixing all 26 issues identified in the end-to-end review of the EventDesk full-stack application (`backend/` FastAPI +
    SQLAlchemy 2.0 + PostgreSQL 16 + Redis + Celery + WebSockets; `frontend/` Next.js App Router + TypeScript + Tailwind + shadcn/ui +
    TanStack Query).

    ## Global Rules & Constraints (Must Follow)
    1. Read `AGENTS.md`, `docs/API_CONTRACT.md`, `docs/ERD.md`, `docs/ARCHITECTURE.md`, `docs/DECISIONS.md`, and `docs/SECURITY.md` before
    editing.
    2. Preserve all concurrency invariants (`SELECT ... FOR UPDATE`, global `Event -> Booking` lock order, DB `CHECK` constraints, ADR
    001–003 post-commit side effects, soft-delete semantics).
    3. Whenever any API request/response schema or DB schema changes, update `docs/API_CONTRACT.md` and/or `docs/ERD.md`, create proper
    Alembic migrations, and regenerate `frontend/types/api.ts` via `cd frontend && npm run generate:api`.
    4. Do **not** add new external third-party dependencies without asking first.
    5. Do **not** run `git commit` or `git push`.
    6. Write or update unit/integration tests for every backend fix and verify frontend `typecheck`, `lint`, and `build` pass cleanly.

    ---

    ## Phase 1 — Critical Fixes

    ### 1. Production `SECRET_KEY` & `DEBUG` Startup Guard
    - **Files:** `backend/app/core/config.py` (L14–16, L51–52), `backend/app/db/session.py` (L11–17), `.env.example`
    - **Fix:**
      - Change default `DEBUG: bool = False` in `Settings` and add `SQL_ECHO: bool = False` (use `echo=settings.SQL_ECHO` in
      `create_async_engine`).
      - Add a `@model_validator(mode="after")` on `Settings` that raises `ValueError` whenever `self.ENVIRONMENT.lower() != "development"`
      and any of the following hold:
        - `self.SECRET_KEY == "replace_with_a_secure_random_secret_key_in_production"`
        - `len(self.SECRET_KEY) < 32`
        - `self.DEBUG is True`
      - Update `.env.example` with `SQL_ECHO=False` and add tests in `backend/tests/` verifying startup rejection in non-development
      environments.

    ### 2. CSRF, `Origin`, and `Content-Type` Protection on Next.js BFF Auth Routes
    - **Files:** `frontend/lib/server/auth.ts` (L32–78, L161–194), `frontend/app/api/auth/login/route.ts` (L15–63),
    `frontend/app/api/auth/refresh/route.ts` (L6–8), `frontend/app/api/auth/session/route.ts` (L6–8),
    `frontend/app/api/auth/logout/route.ts` (L66–126), `frontend/lib/api/auth.ts` (L13–39, L81–98), `frontend/lib/api/client.ts` (L53–57),
    `frontend/middleware.ts` (L24–42)
    - **Fix:**
      - Add `assertSameOriginCsrf(request: NextRequest, { requireJson?: boolean }): NextResponse | null` in `frontend/lib/server/auth.ts`
      that:
        1. Verifies `Origin` matches the request host/origin (or `Referer` if `Origin` is absent on same-origin calls, rejecting
        cross-origin `Sec-Fetch-Site` values like `cross-site` / `same-site` when mismatched).
        2. Requires custom header `X-Requested-With: EventDesk` on all `POST /api/auth/*` requests.
        3. When `requireJson` is true (e.g., `/api/auth/login`), verifies `Content-Type` starts with `application/json` before calling
        `request.json()`.
      - Call this guard at the top of `POST` in `/api/auth/login`, `/api/auth/refresh`, `/api/auth/session`, and `/api/auth/logout`.
      - Send `X-Requested-With: EventDesk` from `frontend/lib/api/auth.ts` and `frontend/lib/api/client.ts` (and update
      `frontend/scripts/verify-auth-flow.mjs` accordingly).
      - Scope `eventdesk_refresh` cookie to `path: "/api/auth"` and keep a lightweight presence/role indicator cookie (or `eventdesk_role`)
      on `path: "/"` for `frontend/middleware.ts` route gating.

    ### 3. Eliminate Multi-Tab & Intra-Tab Refresh Token Rotation Race
    - **Files:** `frontend/lib/auth/session.ts`, `frontend/lib/api/auth.ts` (L55–79), `frontend/lib/api/client.ts` (L47–86),
    `frontend/lib/auth/auth-provider.tsx` (L44–78), `frontend/lib/server/auth.ts` (L161–194), `backend/app/auth/token_service.py` (L109–132)
    - **Fix:**
      - Consolidate `restoreSession()` and `refreshAccessToken()` into a single shared in-flight promise (`refreshSessionOnce()`) in
      `frontend/lib/auth/session.ts` so `AuthProvider` and `apiFetch` never trigger concurrent cookie rotations inside the same tab.
      - Coordinate cross-tab refreshes using `navigator.locks?.request("eventdesk-auth-refresh", ...)` (with a graceful fallback if
      unavailable) and broadcast rotated `{ access_token, expires_in, user }` (and logout events) via `BroadcastChannel("eventdesk-auth")`
      so sibling tabs update in-memory state without rotating the cookie again.
      - On the backend (`token_service.py`), add a short grace window (e.g., 5 seconds) or idempotent replacement tracking for recently
      rotated refresh tokens—or ensure `rotateSessionFromCookie` only clears cookies when a token is definitively invalid rather than racing
      a sibling tab's rotation.

    ### 4. Event Cancellation & Soft-Delete Booking Consistency and Revenue Accounting
    - **Files:** `backend/app/events/service.py` (L353–386, L422–503, L661–707), `backend/app/tasks/notifications.py` (L87–104),
    `backend/app/events/hooks.py` (L9–18)
    - **Fix:**
      - In `update_event` (`backend/app/events/service.py`), when `was_cancelled` is `True`:
        - Inside the same locked transaction, query distinct active `user_id`s holding `Booking.status.in_([BookingStatus.CONFIRMED,
        BookingStatus.PENDING])` and `Booking.deleted_at.is_(None)` for `event.id`.
        - Bulk-update those `Booking` rows to `status = BookingStatus.CANCELLED` and `updated_at = now`.
        - Pass the affected `user_ids` to `hooks.on_event_cancelled` -> `notify_event_cancelled_task.delay(...)` **after** `await
        db.commit()` (so notifications still reach every affected ticket holder even though their bookings are now `CANCELLED`).
      - As defense-in-depth, exclude `Event.status == EventStatus.CANCELLED` from confirmed revenue/ticket-sales queries in
      `list_managed_events` and `get_dashboard_stats`.
      - In `soft_delete_event`, check if any active `CONFIRMED` or `PENDING` bookings exist for `event.id`; if so, raise `409 Conflict`
      (`"Cannot delete an event with active bookings. Cancel the event first."`).
      - Add integration tests verifying cancelled events cancel bookings, notify attendees, and exclude cancelled revenue from dashboard
      stats, and that soft-deleting a booked event returns `409`.

    ### 5. Fix Backend Packaging & Production Build Readiness
    - **Files:** `backend/pyproject.toml` (L1–23), `requirements.txt` (L4), `docker-compose.yml`
    - **Fix:**
      - In `backend/pyproject.toml`:
        - Remove `readme = "README.md"` (or create `backend/README.md`).
        - Add `[build-system]` with `requires = ["setuptools>=68.0"]` and `build-backend = "setuptools.build_meta"`.
        - Add `[tool.setuptools.packages.find]` with `include = ["app*"]` so `pip install ./backend` and `python -m build` succeed cleanly
        without flat-layout package conflicts (`app` vs `alembic` vs `tests`).
      - Verify `pip install --no-build-isolation --dry-run ./backend` (or a clean venv install) succeeds.

    ---

    ## Phase 2 — High-Severity Fixes

    ### 6. Allow `GET /api/v1/events/{event_id}` to Return `completed` and `cancelled` Events
    - **Files:** `backend/app/events/service.py` (L298–315), `frontend/components/events/event-detail.tsx` (L206–207, L240–252, L367–381),
    `docs/API_CONTRACT.md` (§3.2)
    - **Fix:**
      - Change `get_event_detail` in `backend/app/events/service.py` from `Event.status == EventStatus.PUBLISHED` to `Event.status !=
      EventStatus.DRAFT` (keeping `Event.deleted_at.is_(None)` and keeping public `GET /events` catalogue restricted to `PUBLISHED`).
      - Update `EventDetail` in `frontend/components/events/event-detail.tsx` to display a clear status badge and booking-panel message for
      `cancelled` and `completed` events while keeping `<EventReviews />` accessible.
      - Update `docs/API_CONTRACT.md` §3.2 and existing event detail tests to reflect that `draft` and soft-deleted events return `404`
      while `published`, `completed`, and `cancelled` events return `200`.

    ### 7. Prevent `int32` and `NUMERIC(10, 2)` Overflow `500` Crashes on Events & Bookings
    - **Files:** `backend/app/schemas/events.py` (L101–102, L147–148), `backend/app/schemas/bookings.py` (L15–19),
    `backend/app/models/booking.py` (L53–56), `backend/app/bookings/service.py` (L154–185),
    `frontend/components/dashboard/event-form-dialog.tsx` (L55–66), new Alembic migration, `docs/ERD.md`
    - **Fix:**
      - Add upper bounds `le=1_000_000` (within signed 32-bit int) to `EventBase.total_tickets` and `EventUpdate.total_tickets`, and
      `le=10_000` to `BookingCreate.quantity`.
      - Create an Alembic migration widening `bookings.total_price` from `Numeric(10, 2)` to `Numeric(14, 2)` (updating
      `backend/app/models/booking.py` and `docs/ERD.md`), and add a defensive check in `create_booking` raising `422` if `total_price`
      exceeds the column maximum.
      - Mirror the `price <= 99_999_999.99` and `total_tickets <= 1_000_000` limits in `eventFormSchema` (`event-form-dialog.tsx`).

    ### 8. Restrict `cancel_booking` for Past, Non-Published, or Soft-Deleted Events
    - **Files:** `backend/app/bookings/service.py` (L328–366), `frontend/components/bookings/my-bookings.tsx` (L301–313),
    `docs/API_CONTRACT.md` (§4.4)
    - **Fix:**
      - In `cancel_booking` (`backend/app/bookings/service.py`):
        - Include `Event.deleted_at.is_(None)` when locking the event row (return `404` if soft-deleted).
        - If `booking.status != BookingStatus.CANCELLED` and `current_user.role != UserRole.ADMIN`, reject with `409 Conflict` when
        `event.status != EventStatus.PUBLISHED` or `_ensure_utc(event.starts_at) <= datetime.now(UTC)`.
      - In `frontend/components/bookings/my-bookings.tsx`, hide or disable the `"Cancel booking"` button when `booking.event.status !==
      "published"` or `new Date(booking.event.starts_at).getTime() <= Date.now()`, with explanatory helper text.
      - Update `docs/API_CONTRACT.md` §4.4 and add tests for past/completed/deleted event booking cancellation attempts.

    ### 9. Harden `admin_update_user` (Duplicate Email Restore `409`, Explicit `deleted_at: null`, Admin Self-Lockout Guard)
    - **Files:** `backend/app/users/service.py` (L86–154), `backend/app/schemas/users.py` (L95–103)
    - **Fix:**
      - Add a `@model_validator(mode="after")` on `AdminUserUpdate` rejecting completely empty payloads (`not self.model_fields_set`).
      - In `admin_update_user`:
        - If `actor_id is not None and actor_id == target_user.id`, reject with `400`/`409` if attempting to set `is_active=False`,
        `is_deleted=True`, non-null `deleted_at`, or demote `role` away from `UserRole.ADMIN`.
        - Handle `"deleted_at" in update_data.model_fields_set` so explicit `{"deleted_at": null}` sets `target_user.deleted_at = None`
        (restoring the user).
        - Wrap `await db.commit()` in `try ... except IntegrityError` -> `await db.rollback()` and raise `409 Conflict` (`"Cannot restore
        user because an active account already uses this email."`).
      - Add tests covering self-lockout rejection, `{"deleted_at": null}` restore, and restore conflict `409`.

    ### 10. Revoke Sessions on Password Change, Enforce Refresh Token Replay Detection, and Bound Login Password Length
    - **Files:** `backend/app/users/service.py` (L21–50), `backend/app/auth/token_service.py` (L109–132), `backend/app/schemas/auth.py`
    (L40–48), `backend/app/schemas/users.py` (L55–59)
    - **Fix:**
      - In `update_current_user` (`backend/app/users/service.py`), when password is changed, call `await revoke_user_tokens(db, user.id)`
      and insert an `AuditLog` (`action="USER_PASSWORD_CHANGE"`, `entity_type="User"`, `entity_id=user.id`) in the same transaction.
      - In `rotate_refresh_token` (`backend/app/auth/token_service.py`), fetch the token with `include_revoked=True, for_update=True`; if
      `token is not None and token.revoked` (outside any multi-tab grace window from Fix #3), call `await revoke_user_tokens(db,
      token.user_id)`, commit the revocation, and raise `InvalidRefreshTokenError`.
      - Add `max_length=128` to `LoginRequest.password`, `UserUpdatePassword.old_password`, and `UserUpdateMe.old_password`.
      - Add Redis-backed sliding-window rate limiting on `/api/v1/auth/login`, `/api/v1/auth/register`, and `/api/v1/auth/refresh`
      (returning `429 Too Many Requests` with `Retry-After`).

    ### 11. Harden WebSocket Auth, Session Expiry Handling, and Close Code `1008` Delivery
    - **Files:** `backend/app/realtime/router.py` (L35–101), `backend/app/realtime/manager.py` (L38–109),
    `frontend/components/notifications/notification-bell.tsx` (L74–82), `frontend/lib/hooks/use-websocket.ts` (L131–155),
    `frontend/lib/auth/auth-provider.tsx` (L60–64), `docs/API_CONTRACT.md` (§6)
    - **Fix:**
      - Validate the WebSocket `Origin` header against `settings.BACKEND_CORS_ORIGINS` (when `Origin` is present).
      - Replace `?token=<jwt>` query-string auth on `/ws/notifications` with first-message authentication (`{"type": "auth", "token":
      "<jwt>"}` sent immediately after `onopen` with a 5s server timeout), or a short-lived single-use WS ticket endpoint, so JWTs never
      appear in access logs. Update `docs/API_CONTRACT.md` §6 and `scripts/verify_fullstack_e2e.py`.
      - When rejecting an unauthorized or invalid-event WebSocket, call `await websocket.accept()` immediately before `await
      websocket.close(code=status.WS_1008_POLICY_VIOLATION)` so browsers receive close code `1008` (instead of `1006`) and
      `use-websocket.ts` stops retrying as intended.
      - Enforce JWT `exp` on open `/ws/notifications` connections (close with `1008` when expired or when a user is deactivated/deleted),
      and schedule a proactive silent refresh timer in `AuthProvider` ~30 seconds before `expires_in` so `NotificationBell` stays connected
      with a fresh token.

    ### 12. Fix Open Redirect Bypass (`?next=/\evil.com`) in `LoginForm`
    - **Files:** `frontend/components/auth/login-form.tsx` (L27–44)
    - **Fix:**
      - Update `getSafeNextPath()` to reject backslashes (`next.includes("\\")`) and control characters, parse with `new URL(next,
      window.location.origin)`, verify `parsed.origin === window.location.origin`, reject `/login` and `/register`, and return
      `${parsed.pathname}${parsed.search}${parsed.hash}`.

    ### 13. Non-Blocking Celery Dispatch & Shared/Multiplexed Redis Pub/Sub
    - **Files:** `backend/app/bookings/hooks.py` (L16–36), `backend/app/events/hooks.py` (L9–18), `backend/app/reviews/hooks.py` (L12–106),
    `backend/app/realtime/pubsub.py` (L24–90), `backend/app/realtime/manager.py` (L14–109), `backend/app/main.py` (L26–33)
    - **Fix:**
      - Wrap synchronous Celery `.delay(...)` calls inside `async def` hooks with `await asyncio.to_thread(...)` so Redis/Kombu latency
      never blocks Uvicorn's event loop.
      - Create a module/lifespan-managed shared `aioredis.Redis` connection pool initialized at startup and closed in `lifespan`
      (`backend/app/main.py`), and reuse it in `pubsub.py` instead of calling `aioredis.from_url()` on every publish.
      - Refactor `ConnectionManager` in `backend/app/realtime/manager.py` to maintain a single `pubsub.listen()` background task per active
      Redis channel and fan out messages to all WebSockets in `self._connections[channel]`, eliminating per-socket Redis connections and
      200ms polling loops.

    ### 14. Secure `docker-compose.yml` Network Bindings & Add SMTP `STARTTLS`/`SMTP_SSL` Support
    - **Files:** `docker-compose.yml` (L10–56), `backend/app/core/config.py` (L56–64), `backend/app/tasks/notifications.py` (L21–40),
    `.env.example`
    - **Fix:**
      - Bind all local dev service ports in `docker-compose.yml` to `127.0.0.1` (`127.0.0.1:${POSTGRES_PORT:-5432}:5432`,
      `127.0.0.1:${REDIS_PORT:-6379}:6379`, `127.0.0.1:${PGADMIN_PORT:-5050}:80`, `127.0.0.1:${MAILPIT_SMTP_PORT:-1025}:1025`,
      `127.0.0.1:${MAILPIT_WEB_PORT:-8025}:8025`) and set `PGADMIN_CONFIG_SERVER_MODE: "True"` (or move `pgadmin`/`mailpit` under `profiles:
      ["dev"]`).
      - Add `SMTP_TLS: bool = False` and `SMTP_SSL: bool = False` to `Settings` and `.env.example`; in `send_email_notification`, use
      `smtplib.SMTP_SSL` when `SMTP_SSL=True`, and call `smtp.ehlo(); smtp.starttls(context=ssl.create_default_context()); smtp.ehlo()`
      before `smtp.login()` when `SMTP_TLS=True`.

    ---

    ## Phase 3 — Medium-Severity Fixes

    ### 15. Fix `BACKEND_CORS_ORIGINS` Parsing, Anchor `env_file` Paths, Derive Celery Redis URLs, and Escape `%` in Alembic
    - **Files:** `backend/app/core/config.py` (L6–11, L37–49, L67–76), `backend/alembic/env.py` (L22)
    - **Fix:**
      - Use `NoDecode` from `pydantic_settings` on `BACKEND_CORS_ORIGINS: Annotated[list[str] | str, NoDecode]` and parse JSON strings with
      `json.loads(v)` when `v.strip().startswith("[")` and comma-separated lists otherwise.
      - Anchor `env_file` to `Path(__file__).resolve()` (`(REPO_ROOT / ".env", BACKEND_DIR / ".env")`) instead of CWD-relative `(".env",
      "../.env")`.
      - Add optional `REDIS_PASSWORD: str = ""` and derive default `REDIS_URL`, `CELERY_BROKER_URL`, and `CELERY_RESULT_BACKEND` from
      `REDIS_HOST`, `REDIS_PORT`, and `REDIS_PASSWORD` when not explicitly overridden.
      - In `backend/alembic/env.py` L22, escape `%`: `config.set_main_option("sqlalchemy.url", settings.ASYNC_DATABASE_URL.replace("%",
      "%%"))`.

    ### 16. Harden `/health/ready` Error Handling, Resource Cleanup, and Output Sanitization
    - **Files:** `backend/app/main.py` (L80–116)
    - **Fix:**
      - Catch `(SQLAlchemyError, OSError, TimeoutError)` for the DB probe.
      - Close `redis_client` in a `finally` block (or ping the shared lifespan Redis client from Fix #13).
      - Log full exception details server-side via `logger.warning(...)` and return fixed `"unhealthy"` values (no raw exception strings) in
      the public HTTP `503` response.

    ### 17. Cap & Scope `@mention` Fan-Out, Block Edits on Soft-Deleted Event Reviews, and Notify Review Authors on Replies
    - **Files:** `backend/app/reviews/mentions.py` (L18–77), `backend/app/reviews/dependencies.py` (L16–41), `backend/app/reviews/hooks.py`
    (L54–80)
    - **Fix:**
      - Cap parsed mentions per comment (e.g., max 10) and limit `resolve_mentioned_users` (e.g., `LIMIT 10`, prioritizing exact email
      matches or users associated with the event) to prevent mass email/notification spam.
      - In `get_managed_review` (`backend/app/reviews/dependencies.py`), verify `review.event is not None and review.event.deleted_at is
      None` (otherwise return `404`).
      - In `on_review_reply_created` (`backend/app/reviews/hooks.py`), dispatch a notification to `parent_author_id` when `parent_author_id
      != author_id` and `parent_author_id` is not already in `mentioned_user_ids`.

    ### 18. Filter Soft-Deleted Events in Booking Queries & Fix Migration `002` `downgrade()`
    - **Files:** `backend/app/bookings/service.py` (L54–77, L206–237),
    `backend/alembic/versions/b7d67ce97c86_002_reviews_soft_delete_and_constraints.py` (L43–58)
    - **Fix:**
      - Join `Event` with `Event.deleted_at.is_(None)` in `_load_booking_with_event` and `list_my_bookings` (consistent with `AGENTS.md` §2
      and Fix #4 blocking soft-delete of booked events).
      - In migration `002`'s `downgrade()`, execute `op.execute("DELETE FROM reviews WHERE parent_id IS NOT NULL OR rating IS NULL")` before
      re-creating the non-null `rating` constraint.

    ### 19. Add Celery Retries/Idempotency, Implement `on_booking_cancelled`, and Implement or Document Celery Beat Tasks
    - **Files:** `backend/app/tasks/notifications.py` (L106–160), `backend/app/tasks/celery_app.py` (L11–22),
    `backend/app/bookings/hooks.py` (L39–53), `docs/ARCHITECTURE.md` (L53–56)
    - **Fix:**
      - Configure `autoretry_for=(SQLAlchemyError, OSError)`, `retry_backoff=True`, `max_retries=3` on Celery notification tasks and pass an
      idempotency/dedupe key stored in `Notification.data` so retries cannot create duplicate notifications/emails.
      - Implement `on_booking_cancelled` in `backend/app/bookings/hooks.py` to dispatch `deliver_notification_task.delay(...)` with
      `NotificationType.BOOKING_CANCELLATION`.
      - Add Celery Beat `beat_schedule` tasks for auto-completing finished `published` events and sending 24-hour `event_reminder`
      notifications (with deduplication), or explicitly update `docs/ARCHITECTURE.md` if deferred.

    ### 20. Standardize `GET /admin/users` Pagination & Complete Admin UI Controls
    - **Files:** `backend/app/users/router.py` (L50–80), `backend/app/users/service.py` (L68–84), `backend/app/schemas/users.py`,
    `frontend/lib/api/admin.ts`, `frontend/components/admin/admin-dashboard.tsx` (L54–77, L194–399), `docs/API_CONTRACT.md` (§2)
    - **Fix:**
      - Return a paginated `AdminUserListResponse` (`{ items, total, limit, offset }`) from `GET /api/v1/admin/users`, update
      `docs/API_CONTRACT.md`, regenerate `frontend/types/api.ts`, and compute `hasNext = offset + users.length < total` in `UsersPanel`.
      - Add Soft-Delete and Restore (`is_deleted: true/false`) controls to `UsersPanel` (disabled for `isSelf`), add `"CATEGORY_CREATE"` and
      `"TAG_CREATE"` to `AUDIT_ACTIONS`, and add a Categories & Tags management tab in `AdminDashboard` wired to `POST /api/v1/categories`
      and `POST /api/v1/tags`.

    ### 21. Client-Side Validation & Debouncing for Catalogue Filters, Audit Filters, and `EventFormDialog`
    - **Files:** `frontend/components/events/events-catalogue.tsx` (L54–86), `frontend/components/admin/admin-dashboard.tsx` (L462–477),
    `frontend/components/dashboard/event-form-dialog.tsx` (L55–66, L381–393)
    - **Fix:**
      - Debounce `priceMin` and `priceMax` in `EventsCatalogue`, validate `priceMin <= priceMax` and `dateFrom <= dateTo` before querying
      (`enabled: !hasRangeError`), and show inline validation hints instead of firing `422` requests.
      - Validate UUID format for `actorIdInput` and `dateFrom <= dateTo` in `AuditLogsPanel` before querying.
      - In `EventFormDialog`, replace `z.coerce.number()` for `total_tickets` with explicit non-empty numeric string parsing so blank input
      shows a required error instead of coercing to `0`, and validate `total_tickets >= (event?.tickets_sold ?? 0)`.

    ### 22. Fix `EventReviews` Eligibility/Pagination Gating & Redirect on Logout From Protected Routes
    - **Files:** `backend/app/schemas/reviews.py`, `backend/app/reviews/service.py` (L146–211), `backend/app/reviews/router.py` (L25–43),
    `frontend/components/events/event-reviews.tsx` (L383–385, L480–558), `frontend/lib/auth/auth-provider.tsx` (L113–135)
    - **Fix:**
      - Add optional authenticated viewer context to `GET /api/v1/events/{event_id}/reviews` returning `viewer_can_review: bool` and
      `viewer_has_reviewed: bool` (checked across all pages in DB), and gate the `"Write a review"` form in `EventReviews` on those flags.
      - In `AuthProvider.logout()`, check `usePathname()` and call `router.replace("/events")` whenever the user signs out while on
      `/bookings`, `/notifications`, `/dashboard`, or `/admin`.

    ### 23. Proactive Token Refresh in `apiFetch` Before Sending Expired-Token Requests
    - **Files:** `frontend/lib/auth/session.ts` (L1–26), `frontend/lib/api/client.ts` (L88–117)
    - **Fix:**
      - Track `hasActiveSession` in `session.ts` (set `true` on `setAccessToken`, `false` on `clearAccessToken` / logout). In `apiFetch`, if
      `hasActiveSession && !getAccessToken() && !path.startsWith("/auth/")`, `await refreshAccessToken()` before sending the first `fetch`.

    ---

    ## Phase 4 — Low-Severity Fixes

    ### 24. Offline-Safe Fonts, Pinned Docker Images, Repo Cleanup, and Unused Frontend Helpers
    - **Files:** `frontend/app/layout.tsx` (L2), `docker-compose.yml` (L35, L45), `frontend/lib/api/auth.ts` (L100–102),
    `frontend/lib/api/bookings.ts` (L39–41), `frontend/lib/api/events.ts` (L93–97), `frontend/components/dashboard/organizer-dashboard.tsx`
    - **Fix:**
      - Switch `Inter` in `app/layout.tsx` to `next/font/local` (or provide a build-safe fallback) so offline/CI `next build` succeeds
      without internet access.
      - Pin `axllent/mailpit` and `dpage/pgadmin4` in `docker-compose.yml` to explicit version tags instead of `:latest`.
      - Remove the duplicate root `EventDesk_Herdr_Multi_Agent_Build_Plan.docx` (keep the copy under `docs/`).
      - Either wire `"Mark completed"` and `"Delete"` actions in `OrganizerDashboard` and a profile/password dialog (`PATCH
      /api/v1/users/me`), or remove unused wrappers (`getMe`, `getBooking`, `deleteEvent`).

    ### 25. Frontend UX Polish (`?next=` Links, Register Auto-Login Fallback, Integer-Cent Math, `@mention` Alignment)
    - **Files:** `frontend/components/events/event-detail.tsx` (L208–211, L387), `frontend/components/events/event-reviews.tsx` (L179–199,
    L477), `frontend/components/auth/register-form.tsx` (L97–119)
    - **Fix:**
      - Pass `?next=${encodeURIComponent(`/events/${event.id}`)}` on `"Sign in to book tickets"` and `"Sign in to review"` links.
      - In `RegisterForm.onSubmit`, handle `loginRequest` errors separately from `registerRequest` errors—if registration succeeded (`201`)
      and auto-login failed, toast `"Account created. Please sign in."` and redirect to `/login`.
      - Compute total price in integer cents: `((Math.round(unitPrice * 100) * quantity) / 100).toFixed(2)`.
      - Align `CommentWithMentions` highlighting with the backend-returned `mentions` array.

    ### 26. JWT `type == "access"` Claim Check & `refresh_tokens` Pruning
    - **Files:** `backend/app/auth/dependencies.py` (L31–43), `backend/app/realtime/router.py` (L43–51),
    `backend/app/auth/token_service.py`, `backend/app/tasks/`
    - **Fix:**
      - Verify `payload.get("type") == "access"` in `get_current_user` and `_authenticate_ws_token` (updating test helper
      `_create_test_user_record` in `backend/tests/conftest.py` L81 to pass `extra_claims={"role": role.value, "type": "access"}`).
      - Add a scheduled cleanup task (or helper in `token_service.py`) to delete `RefreshToken` rows expired for >7 days.

    ---

    ## Verification Checklist (Run After Implementing All Fixes)
    1. **Database Migrations:**
       - `cd backend && .venv/bin/alembic upgrade head`
       - Verify downgrade/upgrade round-trip on a test database (including migration `002` with replies present).
    2. **Backend Linting & Full Test Suite (including 50-concurrent-booking test):**
       - `cd backend && .venv/bin/ruff check . && .venv/bin/ruff format --check .`
       - `cd backend && .venv/bin/python -m pytest -v`
    3. **OpenAPI Types & Frontend Verification:**
       - Regenerate types: `cd frontend && npm run generate:api`
       - `cd frontend && npm run typecheck && npm run lint && npm run build`
    4. **End-to-End Verification (with Postgres, Redis, API, Celery worker, and Next.js running):**
       - `cd frontend && npm run verify:auth`
       - `backend/.venv/bin/python scripts/verify_fullstack_e2e.py`
    5. Report back using the `AGENTS.md` §4 Handoff Checklist format (Summary, Files Modified, Contract/Schema Changes, Exact Test Commands
    & Results, Remaining Follow-ups).