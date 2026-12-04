#!/usr/bin/env bash
set -euo pipefail

if [ "${RUN_MIGRATIONS:-true}" = "true" ]; then
  echo "Running Alembic database migrations..."
  alembic upgrade head
fi

if [ "${RUN_CELERY_IN_WEB:-false}" = "true" ]; then
  echo "Starting Celery worker and beat in background..."
  celery -A app.tasks.celery_app worker --beat --loglevel=info --concurrency=1 &
fi

echo "Starting FastAPI server on port ${PORT:-8000}..."
exec uvicorn app.main:app \
  --host 0.0.0.0 \
  --port "${PORT:-8000}" \
  --proxy-headers \
  --forwarded-allow-ips="*"
