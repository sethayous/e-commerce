#!/bin/sh
set -eu

echo "Starting PhsarKhmer Smart E-Commerce API (${APP_ENV:-development})"

wait_for_postgres() {
  python - <<'PY'
import asyncio
import asyncpg
import os

async def main():
    connection = await asyncpg.connect(
        host=os.getenv("POSTGRES_HOST", "localhost"),
        port=int(os.getenv("POSTGRES_PORT", "5432")),
        user=os.getenv("POSTGRES_USER", "ecommerce"),
        password=os.environ["POSTGRES_PASSWORD"],
        database=os.getenv("POSTGRES_DB", "ecommerce"),
        timeout=3,
    )
    await connection.close()

asyncio.run(main())
PY
}

until wait_for_postgres 2>/dev/null; do
  echo "PostgreSQL is unavailable; retrying in 2 seconds"
  sleep 2
done

if [ "${RUN_MIGRATIONS:-true}" = "true" ]; then
  alembic upgrade head
fi

if [ "${APP_ENV:-development}" = "development" ] && [ "${SEED_DATA:-false}" = "true" ]; then
  python scripts/seed_all.py
fi

exec "$@"
