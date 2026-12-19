#!/bin/sh
set -e
alembic upgrade head
if [ "${CLINIC_SEED_DEMO_DATA:-true}" = "true" ]; then
  python -m app.seed
fi
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --workers "${WEB_CONCURRENCY:-1}" --proxy-headers --forwarded-allow-ips="*"
