"""Unit tests for refresh cookie helpers and trusted-origin validation."""

import pytest
from fastapi import Response
from starlette.requests import Request

from app.core.config.settings import settings
from app.core.exceptions.http import ForbiddenException
from app.core.security.cookies import clear_refresh_cookie, set_refresh_cookie
from app.core.security.origin import enforce_trusted_origin


def _request(headers: dict[str, str] | None = None) -> Request:
    raw_headers = [
        (key.lower().encode("latin-1"), value.encode("latin-1"))
        for key, value in (headers or {}).items()
    ]
    return Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/api/v1/auth/refresh",
            "headers": raw_headers,
            "query_string": b"",
            "scheme": "http",
            "server": ("testserver", 80),
            "client": ("127.0.0.1", 12345),
        }
    )


class TestRefreshCookie:
    def test_cookie_is_httponly_and_scoped_to_api(self):
        response = Response()
        set_refresh_cookie(response, "token-value")
        header = response.headers["set-cookie"]

        assert "refresh_token=token-value" in header
        assert "HttpOnly" in header
        assert "Path=/api" in header
        assert "SameSite=lax" in header
        assert f"Max-Age={settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400}" in header
        assert "Secure" not in header

    def test_cookie_is_secure_in_production(self, monkeypatch):
        monkeypatch.setattr(settings, "APP_ENV", "production")
        response = Response()
        set_refresh_cookie(response, "token-value")
        assert "Secure" in response.headers["set-cookie"]

    def test_cookie_secure_flag_can_be_enabled_in_development(self, monkeypatch):
        monkeypatch.setattr(settings, "REFRESH_COOKIE_SECURE", True)
        response = Response()
        set_refresh_cookie(response, "token-value")
        assert "Secure" in response.headers["set-cookie"]

    def test_custom_cookie_attributes_and_clearing(self, monkeypatch):
        monkeypatch.setattr(settings, "REFRESH_COOKIE_NAME", "pk_refresh")
        monkeypatch.setattr(settings, "REFRESH_COOKIE_PATH", "/")
        monkeypatch.setattr(settings, "REFRESH_COOKIE_SAMESITE", "strict")
        monkeypatch.setattr(settings, "REFRESH_COOKIE_DOMAIN", "shop.example.com")

        set_response = Response()
        set_refresh_cookie(set_response, "token-value")
        set_header = set_response.headers["set-cookie"]
        assert "pk_refresh=token-value" in set_header
        assert "Path=/" in set_header
        assert "SameSite=strict" in set_header
        assert "Domain=shop.example.com" in set_header

        clear_response = Response()
        clear_refresh_cookie(clear_response)
        clear_header = clear_response.headers["set-cookie"]
        assert "pk_refresh=" in clear_header
        assert "Max-Age=0" in clear_header
        assert "Path=/" in clear_header
        assert "Domain=shop.example.com" in clear_header
        assert "HttpOnly" in clear_header


class TestTrustedOrigin:
    def test_allows_configured_frontend_origin(self):
        enforce_trusted_origin(_request({"origin": "http://localhost:3000"}))

    def test_origin_comparison_is_case_insensitive(self):
        enforce_trusted_origin(_request({"origin": "HTTP://LOCALHOST:3000"}))

    def test_rejects_untrusted_origin(self):
        with pytest.raises(ForbiddenException):
            enforce_trusted_origin(_request({"origin": "https://evil.example"}))

    def test_rejects_null_origin(self):
        with pytest.raises(ForbiddenException):
            enforce_trusted_origin(_request({"origin": "null"}))

    def test_accepts_configured_referer_fallback(self):
        enforce_trusted_origin(
            _request({"referer": "http://localhost:3000/auth/login"})
        )

    def test_rejects_untrusted_referer(self):
        with pytest.raises(ForbiddenException):
            enforce_trusted_origin(
                _request({"referer": "https://evil.example/attack"})
            )

    def test_allows_non_browser_clients_without_origin_headers(self):
        enforce_trusted_origin(_request())

    def test_rejects_cross_site_fetch_metadata_without_origin(self):
        with pytest.raises(ForbiddenException):
            enforce_trusted_origin(_request({"sec-fetch-site": "cross-site"}))

    def test_allows_same_origin_fetch_metadata(self):
        enforce_trusted_origin(_request({"sec-fetch-site": "same-origin"}))

    def test_allows_configured_cors_origin(self, monkeypatch):
        monkeypatch.setattr(
            settings,
            "BACKEND_CORS_ORIGINS",
            ["https://shop.example.com"],
        )
        enforce_trusted_origin(_request({"origin": "https://shop.example.com"}))
