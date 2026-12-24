"""Shared asynchronous Redis client and cache utilities."""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import Awaitable, Sequence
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

_LOGIN_FAILURE_RECORD_SCRIPT = """
local window = tonumber(ARGV[1])
local result = {}
for i = 1, #KEYS do
    local key = KEYS[i]
    local count = redis.call('INCR', key)
    if count == 1 then
        redis.call('EXPIRE', key, window)
    end
    local ttl = redis.call('TTL', key)
    if ttl < 0 then
        redis.call('EXPIRE', key, window)
        ttl = window
    end
    result[#result + 1] = count
    result[#result + 1] = ttl
end
return result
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


async def get_login_failure(key: str) -> tuple[int, int]:
    """Return ``(failed_attempt_count, ttl_seconds)`` for a throttle key."""
    client = await get_redis()
    async with client.pipeline(transaction=False) as pipe:
        pipe.get(key)
        pipe.ttl(key)
        count_raw, ttl_raw = await pipe.execute()
    return int(count_raw or 0), max(0, int(ttl_raw or 0))


async def record_login_failures(
    keys: Sequence[str],
    window_seconds: int,
) -> list[tuple[int, int]]:
    """Atomically increment failure counters and return ``(count, ttl)`` pairs."""
    if not keys:
        return []
    client = await get_redis()
    raw = await cast(
        Awaitable[Any],
        client.eval(
            _LOGIN_FAILURE_RECORD_SCRIPT,
            len(keys),
            *keys,
            str(window_seconds),
        ),
    )
    return [
        (int(raw[index]), max(0, int(raw[index + 1])))
        for index in range(0, len(raw) - 1, 2)
    ]


async def clear_login_failures(keys: Sequence[str]) -> None:
    """Delete the given failed-login counter keys."""
    if not keys:
        return
    client = await get_redis()
    await client.delete(*keys)
