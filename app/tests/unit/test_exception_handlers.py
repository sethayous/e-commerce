"""Unit tests for exception response traceback gating and settings guardrails."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError

from app.core.config.settings import Settings, settings
from app.core.exceptions.handlers import register_exception_handlers
from app.core.exceptions.http import RateLimitException


def _boom_app() -> FastAPI:
    app = FastAPI()
    register_exception_handlers(app)

    @app.get("/boom")
    async def boom() -> None:
        raise RuntimeError("sensitive internal failure detail")

    @app.get("/throttled")
    async def throttled() -> None:
        raise RateLimitException("Slow down", retry_after=42)

    return app


async def _get_boom() -> tuple[int, dict]:
    transport = ASGITransport(app=_boom_app(), raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        response = await client.get("/boom")
    return response.status_code, response.json()


class TestRateLimitHeaders:
    @pytest.mark.asyncio
    async def test_app_exception_headers_are_preserved(self):
        transport = ASGITransport(app=_boom_app())
        async with AsyncClient(
            transport=transport, base_url="http://testserver"
        ) as client:
            response = await client.get("/throttled")

        assert response.status_code == 429
        assert response.headers["retry-after"] == "42"
        assert response.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"
        assert response.json()["error"]["message"] == "Slow down"


class TestTracebackExposure:
    @pytest.mark.asyncio
    async def test_traceback_hidden_by_default_even_with_debug_enabled(
        self, monkeypatch
    ):
        monkeypatch.setattr(settings, "APP_ENV", "development")
        monkeypatch.setattr(settings, "DEBUG", True)
        monkeypatch.setattr(settings, "EXPOSE_TRACEBACKS", False)

        status_code, body = await _get_boom()

        assert status_code == 500
        error = body["error"]
        assert error["code"] == "INTERNAL_SERVER_ERROR"
        assert error["message"] == "An unexpected error occurred"
        assert error["details"] == {}
        assert "sensitive internal failure detail" not in str(body)
        assert "traceback" not in error["details"]

    @pytest.mark.asyncio
    @pytest.mark.parametrize("app_env", ["development", "test"])
    async def test_traceback_exposed_only_when_explicitly_enabled_in_local_envs(
        self, monkeypatch, app_env: str
    ):
        monkeypatch.setattr(settings, "APP_ENV", app_env)
        monkeypatch.setattr(settings, "EXPOSE_TRACEBACKS", True)

        status_code, body = await _get_boom()

        assert status_code == 500
        traceback_text = body["error"]["details"]["traceback"]
        assert "RuntimeError: sensitive internal failure detail" in traceback_text

    @pytest.mark.asyncio
    @pytest.mark.parametrize("app_env", ["staging", "production"])
    async def test_traceback_never_exposed_in_staging_or_production(
        self, monkeypatch, app_env: str
    ):
        monkeypatch.setattr(settings, "APP_ENV", app_env)
        monkeypatch.setattr(settings, "EXPOSE_TRACEBACKS", True)

        status_code, body = await _get_boom()

        assert status_code == 500
        assert body["error"]["details"] == {}
        assert "sensitive internal failure detail" not in str(body)


class TestSecuritySettingsValidation:
    def _settings(self, **overrides) -> Settings:
        values = {
            "_env_file": None,
            "SECRET_KEY": "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
            "POSTGRES_PASSWORD": "test-password",
        }
        values.update(overrides)
        return Settings(**values)

    def test_defaults_do_not_trust_proxy_headers_or_expose_tracebacks(self):
        configured = self._settings()
        assert configured.TRUSTED_PROXIES == []
        assert configured.EXPOSE_TRACEBACKS is False

    def test_accepts_valid_trusted_proxy_entries(self):
        configured = self._settings(
            TRUSTED_PROXIES=["10.0.0.0/8", "172.16.0.0/12", "127.0.0.1"]
        )
        assert configured.TRUSTED_PROXIES == [
            "10.0.0.0/8",
            "172.16.0.0/12",
            "127.0.0.1",
        ]

    @pytest.mark.parametrize("value", ["not-an-ip", "10.0.0.0/99", "999.1.1.1"])
    def test_rejects_invalid_trusted_proxy_entries(self, value: str):
        with pytest.raises(ValidationError, match="TRUSTED_PROXIES"):
            self._settings(TRUSTED_PROXIES=[value])

    @pytest.mark.parametrize("app_env", ["staging", "production"])
    def test_rejects_traceback_exposure_in_staging_and_production(self, app_env: str):
        with pytest.raises(ValidationError, match="EXPOSE_TRACEBACKS"):
            self._settings(APP_ENV=app_env, EXPOSE_TRACEBACKS=True)

    @pytest.mark.parametrize("app_env", ["development", "test"])
    def test_allows_traceback_exposure_in_local_environments(self, app_env: str):
        configured = self._settings(APP_ENV=app_env, EXPOSE_TRACEBACKS=True)
        assert configured.EXPOSE_TRACEBACKS is True
