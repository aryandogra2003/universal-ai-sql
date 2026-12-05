#!/bin/sh
# Migrate, then serve. For hosts without a separate pre-deploy step (Render's free plan).
set -e
alembic upgrade head
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --proxy-headers --forwarded-allow-ips '*' --no-server-header
