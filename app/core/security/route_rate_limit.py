"""Fail-open per-route Redis rate limiting for sensitive endpoints."""

from __future__ import annotations

import logging

from app.core.config.settings import settings
from app.core.database import redis as redis_module
from app.core.exceptions.http import RateLimitException

logger = logging.getLogger(__name__)


async def enforce_route_rate_limit(
    key: str,
    max_requests: int,
    window_seconds: int,
) -> None:
    """Enforce a per-route limit when Redis rate limiting is enabled.

    Redis failures fail open so a cache outage cannot take down the API. The
    lookup goes through ``app.core.database.redis`` so tests can patch the
    shared ``check_rate_limit`` helper.
    """
    if not settings.ENABLE_RATE_LIMITING:
        return
    try:
        allowed, _remaining = await redis_module.check_rate_limit(
            key,
            max_requests,
            window_seconds,
        )
    except Exception:
        logger.warning("Route rate limit check failed for key %s", key, exc_info=True)
        return
    if not allowed:
        raise RateLimitException(
            "Too many requests. Please slow down.",
            retry_after=window_seconds,
        )
