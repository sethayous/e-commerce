"""Redis-backed failed-login throttling keyed by normalized email and client IP."""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass

from app.core.config.settings import settings
from app.core.database import redis as redis_module
from app.core.exceptions.http import RateLimitException

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class LoginThrottleKeys:
    """Redis keys tracking failed login attempts for one attempt context."""

    email: str
    ip: str | None = None


def build_login_throttle_keys(
    normalized_email: str, ip_address: str | None
) -> LoginThrottleKeys:
    """Derive non-PII Redis keys for the normalized email and client IP."""
    email_digest = hashlib.sha256(normalized_email.encode("utf-8")).hexdigest()
    email_key = f"login-fail:email:{email_digest}"
    ip_key = f"login-fail:ip:{ip_address}" if ip_address else None
    return LoginThrottleKeys(email=email_key, ip=ip_key)


async def enforce_login_throttle(keys: LoginThrottleKeys) -> None:
    """Reject login attempts that already exhausted a failure budget.

    Redis outages fail open so legitimate users are not locked out; the
    attempt is logged for operators instead.
    """
    if not settings.LOGIN_THROTTLE_ENABLED:
        return

    checks: list[tuple[str, int]] = [
        (keys.email, settings.LOGIN_MAX_FAILED_ATTEMPTS)
    ]
    if keys.ip:
        checks.append((keys.ip, settings.LOGIN_IP_MAX_FAILED_ATTEMPTS))

    try:
        retry_after = 0
        for key, limit in checks:
            count, ttl = await redis_module.get_login_failure(key)
            if count >= limit:
                retry_after = max(
                    retry_after, ttl or settings.LOGIN_FAILED_WINDOW_SECONDS
                )
    except Exception as exc:  # pragma: no cover - defensive fail-open path
        logger.warning("Login throttling unavailable; allowing login attempt: %s", exc)
        return

    if retry_after:
        raise RateLimitException(
            "Too many failed login attempts. Please try again later.",
            retry_after=retry_after,
        )


async def record_login_failure(keys: LoginThrottleKeys) -> None:
    """Increment failure counters; Redis errors fail open with a warning."""
    if not settings.LOGIN_THROTTLE_ENABLED:
        return
    active_keys = [key for key in (keys.email, keys.ip) if key]
    try:
        await redis_module.record_login_failures(
            active_keys, settings.LOGIN_FAILED_WINDOW_SECONDS
        )
    except Exception as exc:  # pragma: no cover - defensive fail-open path
        logger.warning("Unable to record failed login attempt: %s", exc)


async def clear_email_failures(keys: LoginThrottleKeys) -> None:
    """Reset the email counter after a successful authentication.

    The IP counter intentionally stays time-windowed so a valid account cannot
    be used to reset an address-wide guessing budget.
    """
    if not settings.LOGIN_THROTTLE_ENABLED:
        return
    try:
        await redis_module.clear_login_failures([keys.email])
    except Exception as exc:  # pragma: no cover - defensive fail-open path
        logger.warning("Unable to clear failed login attempts: %s", exc)
