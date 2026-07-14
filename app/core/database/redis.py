"""Shared asynchronous Redis client and cache utilities."""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import Awaitable
from typing import Any, cast

import redis.asyncio as aioredis
from redis.asyncio import Redis

from app.core.config.settings import settings

logger = logging.getLogger(__name__)
_redis_client: Redis | None = None

_RATE_LIMIT_SCRIPT = """
local key = KEYS[1]
local now = tonumber(ARGV[1])
local window_start = tonumber(ARGV[2])
local member = ARGV[3]
local max_requests = tonumber(ARGV[4])
local ttl = tonumber(ARGV[5])
redis.call('ZREMRANGEBYSCORE', key, '-inf', window_start)
local count = redis.call('ZCARD', key)
if count >= max_requests then
    redis.call('EXPIRE', key, ttl)
    return {0, 0}
end
redis.call('ZADD', key, now, member)
count = count + 1
redis.call('EXPIRE', key, ttl)
return {1, max_requests - count}
"""


async def get_redis() -> Redis:
    global _redis_client
    if _redis_client is None:
        _redis_client = aioredis.from_url(
            settings.REDIS_URL,
            encoding="utf-8",
            decode_responses=True,
            max_connections=50,
            socket_connect_timeout=3,
            socket_timeout=5,
            health_check_interval=30,
            retry_on_timeout=True,
        )
        logger.info("Redis client initialized")
    return _redis_client


async def close_redis() -> None:
    global _redis_client
    if _redis_client is not None:
        await _redis_client.aclose()
        _redis_client = None
        logger.info("Redis client closed")


async def check_redis_health() -> bool:
    try:
        client = await get_redis()
        return bool(await client.ping())
    except Exception:
        return False


async def check_rate_limit(
    key: str,
    max_requests: int,
    window_seconds: int,
) -> tuple[bool, int]:
    """Atomically enforce a per-key sliding-window limit."""
    client = await get_redis()
    now_ms = int(time.time() * 1000)
    window_start_ms = now_ms - window_seconds * 1000
    member = f"{now_ms}:{uuid.uuid4().hex}"
    result = await cast(
        Awaitable[Any],
        client.eval(
            _RATE_LIMIT_SCRIPT,
            1,
            key,
            str(now_ms),
            str(window_start_ms),
            member,
            str(max_requests),
            str(window_seconds + 1),
        ),
    )
    allowed = bool(int(result[0]))
    remaining = int(result[1])
    return allowed, remaining
