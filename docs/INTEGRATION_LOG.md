# Integration Log

Record of all reviewed and integrated PRs, merges, and tags.

| Date | Task ID | Summary | Target Branch | Merged By | Test Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
| 2026-11-06 | TASK-001 | Day 0 setup: repo scaffold, docs, Docker Compose (`19de1d1`) | `main` | Orchestrator | Passing (Containers healthy) |
| 2026-11-07 | TASK-002 | Day 1: backend scaffold, core SQLAlchemy models & initial Alembic migration (`7863432`..`3690ce6`) | `main` | Orchestrator | Passing (Schema & health tests) |
| 2026-11-08 | TASK-003 | Day 1–2: Auth endpoints (register, login, refresh rotation, logout), Users & RBAC endpoints (`c6b7009`..`73c6a9c`) | `main` | Orchestrator | Passing (Auth, Users & RBAC tests) |
| 2026-11-10 | TASK-005 | Day 2: Events CRUD, public catalogue filtering/sorting/pagination, categories & tags (`e367d22`..`27f982e`) | `main` | Orchestrator | Passing (Events & taxonomy tests) |
| 2026-11-14 | TASK-004 | Day 1–2: Next.js foundation, design system, BFF HttpOnly refresh auth, login/register pages & middleware (`894e16f`..`e43a498`) | `main` | Orchestrator | Passing (122 backend tests, lint/typecheck/build, 7/7 `verify:auth`) |
| 2026-11-14 | TASK-006 | Day 2: Public event catalogue (filters, sort, pagination, skeletons) & event detail view (`b9341ff`..`f8afd12`) | `main` | Orchestrator | Passing (lint/typecheck/build & route smoke tests) |
