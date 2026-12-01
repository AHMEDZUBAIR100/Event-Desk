# Testing Strategy & Guidelines

## 1. Test Architecture
- **Framework**: `pytest`, `pytest-asyncio`, `httpx` (AsyncClient).
- **Database**: All integration tests run against a real PostgreSQL test instance (never SQLite).

## 2. Concurrency Test Requirements (Day 3 Gate)
To prove zero overselling:
- Create a published future event with a limited ticket capacity (e.g., 10 tickets available).
- Launch 50 concurrent booking requests simultaneously using `asyncio.gather` across 50 independent database sessions behind an `asyncio.Barrier`.
- Assert:
  1. Exactly 10 requests succeed (sum of confirmed `quantity == 10`).
  2. The remaining 40 requests fail cleanly with HTTP `409 Conflict` (sold out / insufficient tickets).
  3. `tickets_available` in PostgreSQL ends at exactly `0`.
  4. No deadlocks or unhandled `500` exceptions occur.
- Also verify concurrent book + cancel inventory consistency, concurrent double-cancel idempotency, and full transaction rollback (no ghost bookings, ticket loss, audit rows, or post-commit hooks) when an error occurs mid-transaction.

## 3. Standard Test Execution Commands
- Run all tests: `pytest backend/tests -v`
- Run auth tests: `pytest backend/tests/test_auth -v`
- Run concurrency tests: `pytest backend/tests/test_bookings/test_concurrency.py -v`
