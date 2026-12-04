# API Contract Specification

All endpoints are prefixed with `/api/v1`. Authentication uses `Bearer <access_token>`.

---

## 1. Authentication (`/api/v1/auth`)

| Method | Endpoint | Auth Required | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/auth/register` | None | Register an `attendee` or `organizer`. Admin self-registration is rejected. Returns `201` with `UserRead`. |
| `POST` | `/auth/login` | None | Authenticate with email/password; returns `access_token`, `refresh_token`, `token_type`, `expires_in`, and the user profile. |
| `POST` | `/auth/refresh` | Valid refresh token (body) | Rotates the refresh token and issues a new `access_token` and `refresh_token`. |
| `POST` | `/auth/logout` | Bearer access token | Revokes the refresh token supplied in the body. Returns `204`. |
| `GET` | `/auth/me` | Authenticated | Deferred. Use `GET /users/me` as the canonical profile endpoint. |

### 1.1 Token response (`AuthResponse`)

```json
{
  "access_token": "<jwt>",
  "refresh_token": "<opaque-random-token>",
  "token_type": "bearer",
  "expires_in": 900,
  "user": { "...UserRead..." }
}
```

### 1.2 `POST /auth/register`

Request:

```json
{
  "email": "user@example.com",
  "password": "StrongPass123!",
  "full_name": "Jane Doe",
  "role": "attendee"
}
```

- `password` is 10–128 characters and must include an uppercase letter, a lowercase letter, a digit, and a symbol; `422` responses list every missing requirement.
- `full_name` is 1–255 non-blank characters (leading/trailing whitespace is trimmed).
- `role` defaults to `attendee`; only `attendee` and `organizer` are accepted.
- Emails are normalized to lowercase and looked up case-insensitively.
- A soft-deleted account's email may be reused.
- Responses: `201` `UserRead`, `403` admin self-registration, `409` duplicate active email, `422` validation error.

### 1.3 `POST /auth/login`

Request:

```json
{ "email": "user@example.com", "password": "StrongPass123!" }
```

- Returns `200` with `AuthResponse`.
- Wrong password, unknown email, inactive user, and soft-deleted user all return the same `401` `{"detail": "Invalid email or password."}`.

### 1.4 `POST /auth/refresh`

Request:

```json
{ "refresh_token": "<opaque-random-token>" }
```

- Returns `200` with `AuthResponse`.
- The presented token is revoked atomically and replaced; reuse of the old token returns `401`.
- Missing, malformed, expired, revoked, or inactive/deleted-owner tokens return `401`.

### 1.5 `POST /auth/logout`

Headers: `Authorization: Bearer <access_token>`

Request:

```json
{ "refresh_token": "<opaque-random-token>" }
```

- Revokes the token only when it belongs to the authenticated user.
- Always returns `204` (idempotent; missing/foreign/already-revoked tokens are ignored).
- Missing or invalid access token returns `401`.

---

## 2. User Management (`/api/v1/users` & `/api/v1/admin/users`)

| Method | Endpoint | Auth Required | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/users/me` | Authenticated | Returns current authenticated user profile (`id`, `email`, `full_name`, `role`, `is_active`, `created_at`, `updated_at`, `deleted_at`). |
| `PATCH` | `/users/me` | Authenticated | Update display name (`full_name`) and/or change password (`old_password` + `new_password`, 10–128 chars with upper, lower, digit, and symbol). Rejects empty updates, partial password pairs, wrong current password, or identical new password. |
| `GET` | `/admin/users` | Admin | List users with paginated envelope `{ items, total, limit, offset }` (`limit`, `offset`, `include_deleted` defaulting to false). |
| `PATCH` | `/admin/users/{id}` | Admin | Update user `role`, toggle `is_active`, or soft-delete/restore (`deleted_at`, `is_deleted`). Deactivation or soft-delete automatically revokes all active refresh tokens. Records audit trail. |

---

## 3. Events (`/api/v1/events`)

| Method | Endpoint | Auth Required | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/events` | None | Public catalogue of published, non-deleted events with filters, sorting, and pagination. |
| `GET` | `/events/mine` | Organizer / Admin | Paginated list of managed events (all statuses, excluding soft-deleted) with `tickets_sold`, `revenue`, and `bookings_count`. Organizers see only their own events; admins see all. |
| `GET` | `/events/stats` | Organizer / Admin | Aggregated ticket sales, revenue, `revenue_by_event`, and `sales_over_time` analytics scoped to the organizer (or platform-wide for admins). |
| `GET` | `/events/{id}` | None | Get a non-draft, non-deleted event (`published`, `completed`, or `cancelled`) with category, tags, organizer summary, and live availability. |
| `POST` | `/events` | Organizer / Admin | Create an event. `tickets_available` is initialized to `total_tickets`. |
| `PATCH` | `/events/{id}` | Organizer (Owner) / Admin | Partial update and status transitions. Organizers may only modify their own events. |
| `DELETE` | `/events/{id}` | Organizer (Owner) / Admin | Soft-delete an event (`deleted_at` is set; the row is retained). |

### 3.1 `GET /events` — query parameters

| Parameter | Type | Rules |
| :--- | :--- | :--- |
| `page` | int | ≥ 1, default `1`. |
| `size` | int | 1–100, default `20`. |
| `search` | str | Case-insensitive `ILIKE` match on `title`. |
| `category` | str | Category slug. Unknown slug returns an empty page. |
| `tag` | str | Tag slug; repeatable. Multiple tags use **OR** semantics. |
| `date_from` | datetime | `starts_at >= date_from` (ISO 8601). |
| `date_to` | datetime | `starts_at <= date_to` (ISO 8601). |
| `price_min` | decimal | ≥ 0. |
| `price_max` | decimal | ≥ 0. |
| `sort` | enum | `date` (default) or `price`. |
| `order` | enum | `asc` (default) or `desc`. |

Behavior:

- Only `status = published` and `deleted_at IS NULL` events are returned.
- `date_from > date_to` or `price_min > price_max` → `422`.
- Unknown category/tag slugs return an empty page, not `404`.
- Tie-break on `id` for deterministic pagination.

Response `200`:

```json
{
  "items": [ { "...EventRead..." } ],
  "total": 123,
  "page": 1,
  "size": 20
}
```

### 3.2 `GET /events/{id}`

- Returns `200` `EventDetailRead` (same shape as `EventRead`) for `published`, `completed`, and `cancelled` non-deleted events.
- Returns `404` when the event is missing, soft-deleted, or `draft`.

### 3.3 `POST /events`

Request:

```json
{
  "category_id": "9f1c2b3e-0000-4000-8000-000000000000",
  "title": "PyCon 2026",
  "description": "Annual Python conference",
  "venue": "Convention Center",
  "starts_at": "2026-12-01T18:00:00Z",
  "price": "199.00",
  "total_tickets": 500,
  "status": "draft",
  "tag_ids": ["9f1c2b3e-0000-4000-8000-000000000001"]
}
```

- `title`: 1–255 chars; `description`: ≥ 1 char; `venue`: 1–255 chars.
- `price`: decimal `0–99,999,999.99` (`NUMERIC(10,2)`); `total_tickets`: integer `0–1,000,000`.
- `status`: `draft` (default) or `published` on creation; other values → `422`.
- `category_id`, when provided, must reference an existing category; every `tag_ids` entry must reference an existing tag; otherwise `422`.
- `organizer_id` is taken from the authenticated user.
- Responses: `201` `EventRead`, `401` unauthenticated, `403` attendee, `422` validation error.

### 3.4 `PATCH /events/{id}`

Request (`EventUpdate`; all fields optional):

```json
{
  "category_id": null,
  "title": "PyCon 2026 (Updated)",
  "price": "149.00",
  "total_tickets": 600,
  "status": "published",
  "tag_ids": []
}
```

- Omitted fields remain unchanged.
- `category_id: null` clears the category; `tag_ids: []` clears all tags.
- Explicit `null` for `title`, `description`, `venue`, `starts_at`, `price`, `total_tickets`, `status`, or `tag_ids` → `422`.
- Field edits are allowed only while the event is `draft` or `published`; editing `cancelled`/`completed` → `409`.
- `total_tickets` may not drop below the number already sold (`total_tickets - tickets_available`); violation → `409`. Availability is recalculated as `new_total - sold`.
- `tag_ids` replaces the complete tag set.
- The event row is locked with `SELECT ... FOR UPDATE` before validation.
- Responses: `200` `EventRead`, `401`, `403` (attendee or non-owner organizer), `404`, `409` (invalid transition/terminal edit/ticket count), `422`.

### 3.5 Status machine

| Current | Allowed targets |
| :--- | :--- |
| `draft` | `published`, `cancelled` |
| `published` | `cancelled`, `completed` |
| `cancelled` | none (terminal) |
| `completed` | none (terminal) |

Invalid transitions return `409`. A PATCH containing only the event's current status is an idempotent no-op: it returns `200` without changing `updated_at`, writing an audit row, or committing. This also applies to `cancelled` and `completed` events; any actual field edit or real transition on a terminal event still returns `409`.

### 3.6 `DELETE /events/{id}`

- Sets `deleted_at`; the row is never hard-deleted and disappears from the catalogue and detail endpoints.
- Rejects deletion with `409` if the event still has active (`confirmed` or `pending`, non-deleted) bookings.
- Responses: `204`; `401` unauthenticated; `403` non-owner organizer/attendee; `404` missing or already deleted; `409` event has active bookings.

### 3.7 Event response shape (`EventRead`)

```json
{
  "id": "uuid",
  "organizer_id": "uuid",
  "organizer": { "id": "uuid", "full_name": "Jane Doe" },
  "category_id": "uuid | null",
  "category": { "id": "uuid", "name": "Conferences", "slug": "conferences" },
  "title": "PyCon 2026",
  "description": "Annual Python conference",
  "venue": "Convention Center",
  "starts_at": "2026-12-01T18:00:00Z",
  "price": "199.00",
  "total_tickets": 500,
  "tickets_available": 500,
  "status": "draft",
  "tags": [{ "id": "uuid", "name": "python", "slug": "python" }],
  "created_at": "2026-11-10T12:00:00Z",
  "updated_at": "2026-11-10T12:00:00Z"
}
```

`price` is a decimal serialized as a JSON string. `deleted_at` is never exposed.

### 3.8 Categories & tags

| Method | Endpoint | Auth Required | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/categories` | None | List categories ordered by name. |
| `POST` | `/categories` | Admin | Create a category. Body: `name` (1–100), optional `slug` (1–120), optional `description`. |
| `GET` | `/tags` | None | List tags ordered by name. |
| `POST` | `/tags` | Admin | Create a tag. Body: `name` (1–50), optional `slug` (1–60). |

- When `slug` is omitted it is generated from `name`; generated collisions receive a numeric suffix. If concurrent creates race for the same generated slug, the losing request retries with the next available suffix (up to 10 attempts); both requests normally succeed with distinct slugs.
- An explicitly supplied duplicate slug → `409`; explicit slugs are never rewritten.
- Non-admin writes → `403`; unauthenticated writes → `401`.
- Taxonomy update/delete are not implemented in this iteration.

### 3.9 Audit actions

`EVENT_CREATE`, `EVENT_UPDATE`, `EVENT_CANCEL`, `EVENT_DELETE`, `CATEGORY_CREATE`, and `TAG_CREATE` are written to `audit_logs` in the same transaction as the change.

---

## 4. Bookings (`/api/v1/events/{id}/bookings` & `/api/v1/bookings`)

| Method | Endpoint | Auth Required | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/events/{id}/bookings` | Authenticated | Book tickets (`quantity >= 1`) inside a row-locked (`SELECT ... FOR UPDATE`) transaction. |
| `GET` | `/events/{id}/bookings` | Organizer (Owner) / Admin | Paginated list of non-deleted bookings for a managed event with attendee summary (`id`, `full_name`, `email`) and optional `status` filter. |
| `GET` | `/bookings/me` | Authenticated | Paginated list of the current user's non-deleted bookings with embedded event summary. |
| `GET` | `/bookings/{id}` | Owner / Admin | View a single non-deleted booking with embedded event summary. |
| `DELETE` | `/bookings/{id}` | Owner / Admin | Idempotently cancel a booking and release tickets back to the event pool in one transaction. |

### 4.1 `POST /events/{id}/bookings`

Request (`BookingCreate`):

```json
{
  "quantity": 2
}
```

- `quantity`: integer `1–10,000`.
- Acquires `SELECT ... FOR UPDATE` on the target `events` row (`deleted_at IS NULL`) inside a single PostgreSQL transaction.
- Rules:
  - Missing or soft-deleted event → `404`.
  - Event `status != published` → `409` (`"Only published events can be booked."`).
  - Event `starts_at <= now(UTC)` → `409` (`"Cannot book tickets for an event that has already started."`).
  - `tickets_available == 0` → `409` (`"This event is sold out."`).
  - `tickets_available < quantity` → `409` (`"Not enough tickets available."`).
- Decrements `events.tickets_available`, computes `total_price = event.price * quantity`, inserts `Booking` (`status = confirmed`), and writes a `BOOKING_CREATE` row to `audit_logs` in the **same transaction**.
- Post-commit hooks (notifications and WebSocket availability broadcast) execute only **after** `db.commit()` succeeds (ADR 003).
- Responses: `201` `BookingRead`, `401`, `404`, `409`, `422`.

### 4.2 `GET /bookings/me`

Query parameters:

| Parameter | Type | Rules |
| :--- | :--- | :--- |
| `page` | int | `>= 1`, default `1`. |
| `size` | int | `1–100`, default `20`. |
| `status` | enum | Optional: `pending`, `confirmed`, or `cancelled`. |

- Excludes soft-deleted bookings (`deleted_at IS NULL`). Ordered by `created_at DESC, id DESC`.
- Response `200`:

```json
{
  "items": [ { "...BookingRead..." } ],
  "total": 4,
  "page": 1,
  "size": 20
}
```

### 4.3 `GET /bookings/{id}`

- Returns `200` `BookingRead` for the booking owner or an `admin`.
- Returns `403` for other authenticated users, `404` if missing or soft-deleted.

### 4.4 `DELETE /bookings/{id}`

- Cancels a booking owned by the caller (or any booking if caller is `admin`).
- Acquires row locks in strict global order (`Event` `FOR UPDATE` → `Booking` `FOR UPDATE`) to prevent deadlocks under concurrent bookings and cancellations.
- **Idempotent**: cancelling an already-`cancelled` booking returns `200` `BookingRead` without releasing tickets a second time, writing a duplicate audit row, or firing post-commit hooks.
- Non-admin callers receive `409 Conflict` if the event is not `published` or has already started (`starts_at <= now(UTC)`). Soft-deleted events return `404`.
- When transitioning from active (`confirmed`/`pending`) to `cancelled`, restores `events.tickets_available += booking.quantity` and writes `BOOKING_CANCEL` to `audit_logs` in the same transaction; post-commit hooks run only after commit.
- Responses: `200` `BookingRead`, `401`, `403`, `404`, `409`.

### 4.5 Booking response shape (`BookingRead`)

```json
{
  "id": "uuid",
  "user_id": "uuid",
  "event_id": "uuid",
  "quantity": 2,
  "total_price": "398.00",
  "status": "confirmed",
  "event": {
    "id": "uuid",
    "title": "PyCon 2026",
    "venue": "Convention Center",
    "starts_at": "2026-12-01T18:00:00Z",
    "price": "199.00",
    "status": "published",
    "tickets_available": 498,
    "total_tickets": 500,
    "category": { "id": "uuid", "name": "Conferences", "slug": "conferences" }
  },
  "created_at": "2026-11-15T12:00:00Z",
  "updated_at": "2026-11-15T12:00:00Z"
}
```

`total_price` and `event.price` are serialized as decimal strings. `deleted_at` is never exposed.

### 4.6 Audit actions

`BOOKING_CREATE` and `BOOKING_CANCEL` are written to `audit_logs` in the same database transaction as the inventory mutation.

---

## 5. Reviews (`/api/v1/events/{id}/reviews` & `/api/v1/reviews`)

| Method | Endpoint | Auth Required | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/events/{id}/reviews` | Optional Auth | Paginated top-level reviews (`page`, `size`) with one-level `replies`, parsed `@mentions`, `average_rating`, `viewer_can_review`, and `viewer_has_reviewed`. Returns `404` for missing, soft-deleted, or `draft` events. |
| `POST` | `/events/{id}/reviews` | Authenticated | Create a top-level review (confirmed non-deleted booking required; `rating` 1–5; one active review per user per event) or a one-level reply when `parent_id` is supplied (event organizer or `admin` only; `rating` must be omitted). |
| `POST` | `/reviews/{id}/replies` | Organizer (Event Owner) / Admin | Create a one-level reply to a top-level review. Replying to a reply returns `400`. |
| `PATCH` | `/reviews/{id}` | Author / Admin | Edit `rating` and/or `comment` on own review/reply (or any for `admin`). Rejects `rating` on replies (`422`). Dispatches `mention` notifications for newly added `@mentions` after commit. |
| `DELETE` | `/reviews/{id}` | Author / Admin | Soft-delete own review/reply (or any for `admin`). Deleting a top-level review cascades soft-delete to its active replies. Returns `204`. |

### 5.1 Review rules & side effects

- `@mentions` are parsed from `comment` (`@handle` or `@email@domain.tld`) and exposed in `mentions`. Plain email addresses without a leading `@` are ignored.
- Audit actions `REVIEW_CREATE`, `REVIEW_REPLY_CREATE`, `REVIEW_UPDATE`, and `REVIEW_DELETE` are written in the same transaction.
- Post-commit Celery hooks trigger `new_review` (to the event organizer) and `mention` (to resolved active users excluding the author) strictly after `db.commit()`.

---

## 6. Notifications & WebSockets

| Method | Endpoint | Auth Required | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/notifications` | Authenticated | List current user's notifications with pagination (`page`, `size`), optional `type` filter (`booking_confirmed`, `event_cancelled`, `new_review`, `mention`, etc.), and optional `is_read` filter. |
| `GET` | `/notifications/unread-count` | Authenticated | Return `{"unread_count": <int>}` for the current user. |
| `PATCH` | `/notifications/read-all` | Authenticated | Mark all unread notifications for the current user as read; returns `{"updated_count": <int>}`. |
| `PATCH` | `/notifications/{id}/read` | Owner | Mark a single notification as read (`403` for other users, `404` if missing). |
| `PATCH` | `/notifications/{id}/unread` | Owner | Mark a single notification as unread (`403` for other users, `404` if missing). |
| `WS` | `/ws/events/{id}` | None | Broadcasts `{"type": "tickets_available", "event_id": "<uuid>", "tickets_available": <int>}` via Redis pub/sub whenever a booking, booking cancellation, or event capacity change commits. Validates `Origin` when present and rejects missing/draft/deleted events with `1008`. |
| `WS` | `/ws/notifications` | Authenticated (First-message JWT) | Validates `Origin` when present, accepts connection, and requires `{"type": "auth", "token": "<access_token>"}` as the first message within 5 seconds (rejecting invalid/expired/deactivated users or expired sessions with `1008`). Streams live `NotificationRead` JSON payloads via Redis pub/sub (`eventdesk:notifications:{user_id}`). |

---

## 7. Admin Audit Logs (`/api/v1/audit-logs`)

| Method | Endpoint | Auth Required | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/audit-logs` | Admin | Paginated audit trail (`page`, `size`) ordered newest-first (`created_at DESC, id DESC`), with optional filters `actor_id`, `action` (case-insensitive), `entity_type` (case-insensitive), `date_from`, and `date_to` (`date_from > date_to` → `422`). |

Response `200` (`AuditLogListResponse`):
```json
{
  "items": [
    {
      "id": "uuid",
      "actor_id": "uuid | null",
      "actor": {
        "id": "uuid",
        "email": "admin@example.com",
        "full_name": "Admin User",
        "role": "admin"
      },
      "action": "BOOKING_CREATE",
      "entity_type": "Booking",
      "entity_id": "uuid",
      "metadata": { "event_id": "uuid", "quantity": 2 },
      "created_at": "2026-12-02T12:00:00Z"
    }
  ],
  "total": 1,
  "page": 1,
  "size": 20
}
```

---

## 8. Standard Error Format

Target envelope:
```json
{
  "detail": "Error description message",
  "code": "SPECIFIC_ERROR_CODE",
  "status_code": 400
}
```

**Implementation note (current):** existing endpoints, including `/auth/*`, return FastAPI's
standard `{"detail": "Error description message"}` shape. The `code`/`status_code` envelope is
a planned cross-cutting follow-up so it can be applied consistently to every route.
