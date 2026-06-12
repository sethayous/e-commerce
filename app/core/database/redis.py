"""
Redis client singleton.

Provides a shared async Redis connection pool used by:
  - Cache layer (analytics, recommendations)
  - Rate limiter
  - Session storage
  - Pub/Sub for WebSocket scale-out

Usage:
    from app.core.database.redis import get_redis
    redis = await get_redis()
    await redis.set("key", "value", ex=300)
"""

from __future__ import annotations

import logging
from typing import Optional

import redis.asyncio as aioredis
from redis.asyncio import Redis

from app.core.config.settings import settings

logger = logging.getLogger(__name__)

_redis_pool: Optional[Redis] = None


async def get_redis() -> Redis:
    """
    Returns the shared Redis connection pool.
    Creates it on first call (lazy init).
    """
    global _redis_pool
    if _redis_pool is None:
        _redis_pool = aioredis.from_url(
            settings.REDIS_URL,
            encoding="utf-8",
            decode_responses=True,
            max_connections=20,
            socket_connect_timeout=5,
            socket_timeout=5,
            retry_on_timeout=True,
        )
        logger.info("Redis connection pool initialised: %s", settings.REDIS_URL)
    return _redis_pool


async def close_redis() -> None:
    """Close the Redis pool. Called on application shutdown."""
    global _redis_pool
    if _redis_pool is not None:
        await _redis_pool.aclose()
        _redis_pool = None
        logger.info("Redis connection pool closed")


async def check_redis_health() -> bool:
    """Ping Redis. Used by /health endpoint."""
    try:
        r = await get_redis()
        return await r.ping()
    except Exception:
        return False


# ── Rate limiter using sliding window algorithm ────────────────────────────────


async def check_rate_limit(
    key: str, max_requests: int, window_seconds: int
) -> tuple[bool, int]:
    """
    Sliding window rate limiter.

    Returns:
        (allowed: bool, remaining: int)

    Usage:
        allowed, remaining = await check_rate_limit(f"rl:{user_id}", 100, 60)
        if not allowed:
            raise RateLimitException()
    """
    r = await get_redis()
    import time

    now = time.time()
    window_start = now - window_seconds

    pipe = r.pipeline()
    pipe.zremrangebyscore(key, "-inf", window_start)  # remove old entries
    pipe.zadd(key, {str(now): now})  # add current request
    pipe.zcard(key)  # count requests in window
    pipe.expire(key, window_seconds + 1)  # auto-expire key
    results = await pipe.execute()

    count = results[2]
    allowed = count <= max_requests
    remaining = max(0, max_requests - count)
    return allowed, remaining
