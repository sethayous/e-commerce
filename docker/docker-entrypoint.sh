#!/bin/sh
# ════════════════════════════════════════════════════════════════════
# docker/docker-entrypoint.sh
# API container entrypoint — runs migrations then starts the server
# ════════════════════════════════════════════════════════════════════
set -e

echo "🚀 Starting PhsarKhmer Smart E-Commerce API..."
echo "   Environment: ${APP_ENV:-development}"
echo "   Python:      $(python --version)"

# ── Wait for PostgreSQL ────────────────────────────────────────────
echo "⏳ Waiting for PostgreSQL at ${POSTGRES_HOST}:${POSTGRES_PORT}..."
until python -c "
import asyncio, asyncpg, sys

async def check():
    try:
        conn = await asyncpg.connect(
            host='${POSTGRES_HOST:-localhost}',
            port=${POSTGRES_PORT:-5432},
            user='${POSTGRES_USER:-postgres}',
            password='${POSTGRES_PASSWORD}',
            database='${POSTGRES_DB:-ecommerce}',
        )
        await conn.close()
    except Exception as e:
        sys.exit(1)

asyncio.run(check())
" 2>/dev/null; do
    echo "   PostgreSQL unavailable — retrying in 2s..."
    sleep 2
done
echo "✅ PostgreSQL is ready"

# ── Wait for Redis ─────────────────────────────────────────────────
echo "⏳ Waiting for Redis at ${REDIS_HOST}:${REDIS_PORT}..."
until python -c "
import redis, sys
r = redis.Redis(host='${REDIS_HOST:-localhost}', port=${REDIS_PORT:-6379}, socket_timeout=2)
try:
    r.ping()
except Exception:
    sys.exit(1)
" 2>/dev/null; do
    echo "   Redis unavailable — retrying in 2s..."
    sleep 2
done
echo "✅ Redis is ready"

# ── Run database migrations ────────────────────────────────────────
if [ "${RUN_MIGRATIONS:-true}" = "true" ]; then
    echo "🔄 Running Alembic migrations..."
    alembic upgrade head
    echo "✅ Migrations complete"
fi

# ── Seed data (development only) ───────────────────────────────────
if [ "${APP_ENV}" = "development" ] && [ "${SEED_DATA:-false}" = "true" ]; then
    echo "🌱 Seeding development data..."
    python scripts/seed_data.py
fi

# ── Hand off to the CMD ────────────────────────────────────────────
echo "🎯 Starting application: $*"
exec "$@"
