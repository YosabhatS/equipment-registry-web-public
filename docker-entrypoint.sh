#!/bin/sh
set -e

echo "Running Alembic migrations..."
cd /app/web
python -m alembic upgrade head

echo "Starting uvicorn..."
cd /app
exec python -m uvicorn web.main:app --host 0.0.0.0 --port 8000
