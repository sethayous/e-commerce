"""
FastAPI middleware collection.

RateLimitMiddleware   – sliding window rate limiter (Redis-backed)
LoggingMiddleware     – structured request/response logging
SecurityHeadersMiddleware – OWASP-recommended HTTP security headers
"""

from __future__ import annotations

import structlog
from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.types import ASGIApp

from app.core.exceptions.http import RateLimitException

logger = structlog.get_logger(__name__)

# Paths exempt from rate limiting
RATE_LIMIT_EXEMPT_PATHS = {
    "/health",
    "/docs",
    "/redoc",
    "/openapi.json",
    "/api/v1/payments/webhooks/stripe",  # webhooks must not be rate-limited
    "/api/v1/payments/webhooks/paypal",
}


class RateLimitMiddleware(BaseHTTPMiddleware):
    """
    Sliding window rate limiter per IP address.
    Falls back to allow-all if Redis is unavailable (fail-open).
    """

    def __init__(
        self, app: ASGIApp, max_requests: int = 100, window_seconds: int = 60
    ) -> None:
        super().__init__(app)
        self._max_requests = max_requests
        self._window_seconds = window_seconds

    async def dispatch(self, request: Request, call_next) -> Response:
        if request.url.path in RATE_LIMIT_EXEMPT_PATHS:
            return await call_next(request)

        client_ip = self._get_client_ip(request)
        key = f"rl:{client_ip}"

        try:
            from app.core.database.redis import check_rate_limit

            allowed, remaining = await check_rate_limit(
                key, self._max_requests, self._window_seconds
            )
        except Exception:
            # Redis unavailable: fail-open (allow request)
            return await call_next(request)

        if not allowed:
            raise RateLimitException()

        response = await call_next(request)
        response.headers["X-RateLimit-Limit"] = str(self._max_requests)
        response.headers["X-RateLimit-Remaining"] = str(remaining)
        response.headers["X-RateLimit-Window"] = str(self._window_seconds)
        return response

    @staticmethod
    def _get_client_ip(request: Request) -> str:
        forwarded_for = request.headers.get("X-Forwarded-For")
        if forwarded_for:
            return forwarded_for.split(",")[0].strip()
        return request.client.host if request.client else "unknown"


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """
    Adds OWASP-recommended security headers to every response.
    Adjust CSP for your specific frontend origin in production.
    """

    SECURITY_HEADERS = {
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
        "X-XSS-Protection": "1; mode=block",
        "Referrer-Policy": "strict-origin-when-cross-origin",
        "Permissions-Policy": "geolocation=(), camera=(), microphone=()",
        "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
        "Content-Security-Policy": (
            "default-src 'self'; "
            "script-src 'self' 'unsafe-inline'; "
            "style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: https:; "
            "connect-src 'self'; "
            "frame-ancestors 'none';"
        ),
    }

    async def dispatch(self, request: Request, call_next) -> Response:
        response = await call_next(request)
        for header, value in self.SECURITY_HEADERS.items():
            response.headers[header] = value
        return response
