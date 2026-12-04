# EventDesk

> Concurrency-safe Event Management & Ticket Booking Platform.

Built with **FastAPI**, **SQLAlchemy 2.0 (Async)**, **PostgreSQL 16**, **Redis 7**, **Celery**, and **Next.js 15 (App Router)**.

---

## Features

- **Authentication & RBAC**: JWT access tokens with refresh-token rotation handled through Next.js BFF route handlers (`/api/auth/login`, `/api/auth/logout`, `/api/auth/refresh`, `/api/auth/session`), Argon2 password hashing, Redis-backed rate limiting, and role-based permissions (`admin`, `organizer`, `attendee`).
- **Event Catalogue & Management**: Public event discovery (`/events`) and detail views (`/events/[id]`) with categories, tags, soft deletes (`deleted_at`), and organizer ownership enforcement.
- **Concurrency-Safe Bookings**: Ticket reservations and cancellations run inside PostgreSQL transactions using row-level locking (`SELECT ... FOR UPDATE`) to prevent overselling under concurrent load (`/bookings`).
- **Reviews & Mentions**: Attendee event reviews with `@mention` parsing and notification triggers.
- **Real-Time Updates & Async Jobs**: Redis Pub/Sub + WebSocket streams for live ticket availability and notifications (`/notifications`), paired with Celery workers, Celery Beat scheduled tasks, and Mailpit SMTP emails triggered after transaction commits.
- **Organizer & Admin Dashboards**: Organizer analytics (`/dashboard`) and Admin user/audit-log management (`/admin`).

---

## Tech Stack

- **Backend**: Python 3.12+, FastAPI, Pydantic v2, SQLAlchemy 2.0 (`asyncpg`), Alembic, Argon2 (`argon2-cffi`), PyJWT, Celery, WebSockets, Pytest, Ruff
- **Frontend**: Next.js 15 (App Router), React 19, TypeScript, Tailwind CSS, shadcn/ui (Radix UI), TanStack Query, React Hook Form, Zod, Recharts, `openapi-typescript`
- **Infrastructure**: PostgreSQL 16, Redis 7, Mailpit, pgAdmin 4 (`docker-compose.yml`)

---

## Repository Structure

```text
eventdesk/
├── AGENTS.md                  # Master rules and conventions for coding agents
├── README.md                  # Project overview and quick start
├── REQUIREMENTS.md            # Detailed local setup guide (Linux/macOS/Windows)
├── requirements.txt           # Backend Python dependencies (runtime + dev/test)
├── docker-compose.yml         # Local PostgreSQL 16, Redis 7, Mailpit, and pgAdmin
├── servers.json               # pgAdmin server connection definition
├── .env.example               # Template root/backend environment variables
├── docs/                      # Architecture, ERD, API Contract, ADRs, and guides
├── scripts/                   # Full-stack end-to-end verification script
├── backend/
│   ├── alembic/               # Database migrations
│   ├── app/                   # FastAPI modules (auth, users, events, bookings, reviews, notifications, audit, realtime, tasks)
│   ├── tests/                 # Pytest suite (including 50-concurrent-request booking test)
│   └── pyproject.toml         # Backend package metadata and Ruff/Pytest config
└── frontend/
    ├── app/                   # Next.js App Router pages & BFF auth API routes
    ├── components/            # UI components (shadcn/ui + domain components)
    ├── lib/                   # API client, auth helpers, and utilities
    ├── scripts/               # OpenAPI type generation & auth flow verification
    ├── .env.example           # Template frontend environment variables
    └── package.json           # Frontend dependencies and scripts
```

---

## Quick Start (Local Development)

For detailed platform-specific instructions (including Windows PowerShell), see [REQUIREMENTS.md](REQUIREMENTS.md).

### 1. Prerequisites

- Docker & Docker Compose v2
- Python 3.12+
- Node.js 20+ and npm

### 2. Configure Environment Variables

Copy the example templates (local `.env` and `.env.local` files are gitignored and must not be committed):

```bash
cp -n .env.example .env
cp -n frontend/.env.example frontend/.env.local
```

> **Production Note**: Generate a strong `SECRET_KEY` (e.g., `openssl rand -hex 32`) and override all default credentials before deploying outside development.

### 3. Start Infrastructure Services

```bash
docker compose up -d
```

Local service endpoints:
- **PostgreSQL 16**: `localhost:5432`
- **Redis 7**: `localhost:6379`
- **Mailpit Web UI**: `http://localhost:8025` (SMTP on `localhost:1025`)
- **pgAdmin 4 Web UI**: `http://localhost:5050`

### 4. Install Dependencies & Initialize Database

```bash
# Backend Python environment
python3 -m venv backend/.venv
backend/.venv/bin/python -m pip install --upgrade pip
backend/.venv/bin/python -m pip install -r requirements.txt

# Run Alembic migrations
cd backend
.venv/bin/alembic upgrade head
cd ..

# Frontend dependencies
cd frontend
npm ci
cd ..
```

### 5. Run the Application

Open three terminals from the project root:

```bash
# Terminal 1 — FastAPI Backend
cd backend
.venv/bin/uvicorn app.main:app --reload --port 8000
```

```bash
# Terminal 2 — Celery Worker
cd backend
.venv/bin/celery -A app.tasks.celery_app worker --loglevel=info
```

```bash
# Terminal 3 — Next.js Frontend
cd frontend
npm run dev
```

Open `http://localhost:3000` (API docs at `http://localhost:8000/docs`).

---

## Testing & Verification

```bash
# Backend unit, integration & concurrency tests
cd backend
.venv/bin/python -m pytest -q
.venv/bin/ruff check .

# Frontend lint, typecheck & production build
cd ../frontend
npm run lint
npm run typecheck
npm run build
```

With the backend, Celery worker, and frontend running alongside Docker Compose:

```bash
# Verify Next.js BFF auth & cookie lifecycle
cd frontend && npm run verify:auth

# Verify full-stack E2E flows
backend/.venv/bin/python scripts/verify_fullstack_e2e.py
```

---

## Documentation

- [System Architecture](docs/ARCHITECTURE.md)
- [Entity-Relationship Diagram (ERD)](docs/ERD.md)
- [API Contract](docs/API_CONTRACT.md)
- [Architecture Decisions (ADRs)](docs/DECISIONS.md)
- [Security Notes](docs/SECURITY.md)
- [Testing Guide](docs/TESTING.md)
