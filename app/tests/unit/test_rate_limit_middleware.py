"""Unit tests for rate-limit middleware proxy handling and headers."""

from __future__ import annotations

import pytest
from fastapi import Response
from starlette.requests import Request

from app.core.database import redis as redis_module
from app.core.middleware.rate_limit import RateLimitMiddleware


def _request(
    path: str = "/api/v1/products",
    peer: str = "198.51.100.10",
    headers: list[tuple[str, str]] | None = None,
) -> Request:
    raw_headers = [
        (key.lower().encode("latin-1"), value.encode("latin-1"))
        for key, value in (headers or [])
    ]
    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": path,
            "headers": raw_headers,
            "query_string": b"",
            "scheme": "http",
            "server": ("testserver", 80),
            "client": (peer, 12345),
        }
    )


async def _ok(_request: Request) -> Response:
    return Response("ok")


class TestRateLimitMiddleware:
    @pytest.mark.asyncio
    async def test_untrusted_forwarded_header_cannot_bypass_limit(
        self, monkeypatch
    ):
        seen_keys: list[str] = []

        async def fake_check(key: str, max_requests: int, window_seconds: int):
            seen_keys.append(key)
            return True, max_requests - 1

        monkeypatch.setattr(redis_module, "check_rate_limit", fake_check)
        middleware = RateLimitMiddleware(
            app=None,  # dispatch is called directly with a fake call_next
            max_requests=5,
            window_seconds=60,
            trusted_proxies=[],
        )
        request = _request(headers=[("x-forwarded-for", "203.0.113.9")])
        response = await middleware.dispatch(request, _ok)

        assert response.status_code == 200
        assert seen_keys == ["rate-limit:198.51.100.10:/api/v1/products"]

    @pytest.mark.asyncio
    async def test_trusted_proxy_uses_forwarded_client_for_key(self, monkeypatch):
        seen_keys: list[str] = []

        async def fake_check(key: str, max_requests: int, window_seconds: int):
            seen_keys.append(key)
            return True, 4

        monkeypatch.setattr(redis_module, "check_rate_limit", fake_check)
        middleware = RateLimitMiddleware(
            app=None,
            max_requests=5,
            window_seconds=60,
            trusted_proxies=["10.0.0.0/8"],
        )
        request = _request(
            peer="10.0.0.5",
            headers=[("x-forwarded-for", "198.51.100.99, 203.0.113.9")],
        )
        await middleware.dispatch(request, _ok)

        assert seen_keys == ["rate-limit:203.0.113.9:/api/v1/products"]

    @pytest.mark.asyncio
    async def test_denied_response_includes_reset_and_retry_headers(self, monkeypatch):
        async def fake_check(key: str, max_requests: int, window_seconds: int):
            return False, 0

        monkeypatch.setattr(redis_module, "check_rate_limit", fake_check)
        middleware = RateLimitMiddleware(
            app=None,
            max_requests=5,
            window_seconds=60,
        )
        response = await middleware.dispatch(_request(), _ok)

        assert response.status_code == 429
        assert response.headers["Retry-After"] == "60"
        assert response.headers["X-RateLimit-Limit"] == "5"
        assert response.headers["X-RateLimit-Remaining"] == "0"
        assert response.headers["X-RateLimit-Reset"] == "60"

    @pytest.mark.asyncio
    async def test_webhook_paths_are_exempt_from_rate_limiting(self, monkeypatch):
        async def fail_if_called(*args, **kwargs):
            raise AssertionError("rate limit should not run for webhooks")

        monkeypatch.setattr(redis_module, "check_rate_limit", fail_if_called)
        middleware = RateLimitMiddleware(app=None, max_requests=5, window_seconds=60)

        for path in (
            "/api/v1/payments/webhooks/stripe",
            "/api/v1/payments/webhooks/aba-payway",
        ):
            response = await middleware.dispatch(_request(path=path), _ok)
            assert response.status_code == 200

    @pytest.mark.asyncio
    async def test_redis_failure_fails_open(self, monkeypatch):
        async def broken_check(*args, **kwargs):
            raise RuntimeError("redis unavailable")

        monkeypatch.setattr(redis_module, "check_rate_limit", broken_check)
        middleware = RateLimitMiddleware(app=None, max_requests=5, window_seconds=60)
        response = await middleware.dispatch(_request(), _ok)
        assert response.status_code == 200
