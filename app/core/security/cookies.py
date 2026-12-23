"""HttpOnly refresh-token cookie helpers."""

from __future__ import annotations

from fastapi import Response

from app.core.config.settings import settings


def _cookie_kwargs() -> dict[str, object]:
    return {
        "key": settings.REFRESH_COOKIE_NAME,
        "path": settings.REFRESH_COOKIE_PATH,
        "domain": settings.REFRESH_COOKIE_DOMAIN or None,
        "secure": settings.EFFECTIVE_REFRESH_COOKIE_SECURE,
        "httponly": True,
        "samesite": settings.REFRESH_COOKIE_SAMESITE,
    }


def set_refresh_cookie(response: Response, token: str) -> None:
    """Attach the rotating refresh token as an HttpOnly cookie."""
    response.set_cookie(
        value=token,
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 24 * 60 * 60,
        **_cookie_kwargs(),
    )


def clear_refresh_cookie(response: Response) -> None:
    """Expire the refresh-token cookie using the same scope attributes."""
    response.delete_cookie(**_cookie_kwargs())
