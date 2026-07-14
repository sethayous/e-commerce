"""Infrastructure health probes shared by the API and CLI script."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import Any

import aio_pika
import httpx

from app.core.config.settings import settings
from app.core.database.redis import check_redis_health
from app.core.database.session import check_database_health


async def _timed(check: Callable[[], Awaitable[bool]]) -> dict[str, Any]:
    started = time.perf_counter()
    try:
        ok = bool(await asyncio.wait_for(check(), timeout=5.0))
        return {
            "status": "ok" if ok else "error",
            "latency_ms": round((time.perf_counter() - started) * 1000, 1),
        }
    except Exception as exc:
        return {
            "status": "error",
            "latency_ms": round((time.perf_counter() - started) * 1000, 1),
            "error": str(exc),
        }


async def _rabbitmq_health() -> bool:
    connection = await aio_pika.connect_robust(settings.CELERY_BROKER_URL, timeout=5)
    await connection.close()
    return True


async def _elasticsearch_health() -> bool:
    if not settings.ELASTICSEARCH_ENABLED:
        return True
    async with httpx.AsyncClient(timeout=5.0) as client:
        response = await client.get(
            f"{settings.ELASTICSEARCH_URL.rstrip('/')}/_cluster/health"
        )
        response.raise_for_status()
        data = response.json()
        return data.get("status") in {"green", "yellow"}


async def collect_health() -> dict[str, dict[str, Any]]:
    database, redis, rabbitmq, elasticsearch = await asyncio.gather(
        _timed(check_database_health),
        _timed(check_redis_health),
        _timed(_rabbitmq_health),
        _timed(_elasticsearch_health),
    )
    artifact = settings.ML_ARTIFACT_PATH
    return {
        "database": database,
        "redis": redis,
        "rabbitmq": rabbitmq,
        "elasticsearch": elasticsearch,
        "recommendation_model": {
            "status": "ok" if artifact.exists() else "not_trained",
            "path": str(artifact),
        },
    }


def readiness_ok(services: dict[str, dict[str, Any]]) -> bool:
    # PostgreSQL is required. Other systems have graceful application fallbacks.
    return services["database"]["status"] == "ok"
