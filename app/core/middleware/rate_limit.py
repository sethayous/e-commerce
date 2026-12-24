"""Rate limiting and API security-header middleware."""

from __future__ import annotations

from collections.abc import Sequence

from fastapi import Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.types import ASGIApp

from app.core.config.settings import settings
from app.core.security.client_ip import resolve_client_ip

RATE_LIMIT_EXEMPT_PATHS = {
    "/",
    "/health",
    "/health/live",
    "/health/ready",
    "/docs",
    "/redoc",
    "/openapi.json",
    "/api/v1/payments/webhooks/stripe",
    "/api/v1/payments/webhooks/aba-payway",
}


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Redis-backed sliding-window rate limiting with fail-open behavior."""

    def __init__(
        self,
        app: ASGIApp,
        max_requests: int,
        window_seconds: int,
        trusted_proxies: Sequence[str] | None = None,
    ) -> None:
        super().__init__(app)
        self._max_requests = max_requests
        self._window_seconds = window_seconds
        self._trusted_proxies = tuple(trusted_proxies or ())

    async def dispatch(self, request: Request, call_next) -> Response:
        if request.url.path in RATE_LIMIT_EXEMPT_PATHS:
            return await call_next(request)

        from app.core.database.redis import check_rate_limit

        client_ip = self._client_ip(request)
        key = f"rate-limit:{client_ip}:{request.url.path}"
        try:
            allowed, remaining = await check_rate_limit(
                key,
                self._max_requests,
                self._window_seconds,
            )
        except Exception:
            return await call_next(request)

        if not allowed:
            return JSONResponse(
                status_code=429,
                content={
                    "error": {
                        "code": "RATE_LIMIT_EXCEEDED",
                        "message": "Too many requests. Please slow down.",
                        "details": {},
                    }
                },
                headers={
                    "Retry-After": str(self._window_seconds),
                    "X-RateLimit-Limit": str(self._max_requests),
                    "X-RateLimit-Remaining": "0",
                    "X-RateLimit-Reset": str(self._window_seconds),
                },
            )

        response = await call_next(request)
        response.headers["X-RateLimit-Limit"] = str(self._max_requests)
        response.headers["X-RateLimit-Remaining"] = str(remaining)
        response.headers["X-RateLimit-Reset"] = str(self._window_seconds)
        return response

    def _client_ip(self, request: Request) -> str:
        return resolve_client_ip(request, self._trusted_proxies)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Add API-safe browser security headers."""

    async def dispatch(self, request: Request, call_next) -> Response:
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault(
            "Referrer-Policy", "strict-origin-when-cross-origin"
        )
        response.headers.setdefault(
            "Permissions-Policy",
            "camera=(), microphone=(), geolocation=()",
        )
        if settings.APP_ENV == "production":
            response.headers.setdefault(
                "Strict-Transport-Security",
                "max-age=31536000; includeSubDomains",
            )
        return response
