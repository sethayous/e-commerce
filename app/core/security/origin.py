"""Origin validation for cookie-authenticated auth endpoints."""

from __future__ import annotations

from urllib.parse import urlsplit

from fastapi import Request

from app.core.config.settings import settings
from app.core.exceptions.http import ForbiddenException


def _normalize_origin(value: str | None) -> str | None:
    if not value:
        return None
    candidate = value.strip()
    if not candidate or candidate.lower() == "null":
        return None
    parsed = urlsplit(candidate)
    if not parsed.scheme or not parsed.netloc:
        return None
    return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"


def _allowed_origins() -> set[str]:
    origins: set[str] = set()
    for value in settings.TRUSTED_FRONTEND_ORIGINS:
        normalized = _normalize_origin(value)
        if normalized:
            origins.add(normalized)
    return origins


def enforce_trusted_origin(request: Request) -> None:
    """Reject browser requests whose Origin/Referer is not a configured origin.

    Non-browser clients without Origin, Referer, or cross-site Fetch Metadata
    headers are allowed; the refresh cookie is SameSite-scoped and JSON login
    bodies already require a CORS preflight from browsers.
    """
    origin_header = request.headers.get("origin")
    if origin_header is not None:
        origin = _normalize_origin(origin_header)
        if origin is None or origin not in _allowed_origins():
            raise ForbiddenException("Request origin is not allowed")
        return

    referer = request.headers.get("referer")
    if referer:
        origin = _normalize_origin(referer)
        if origin is None or origin not in _allowed_origins():
            raise ForbiddenException("Request origin is not allowed")
        return

    fetch_site = (request.headers.get("sec-fetch-site") or "").strip().lower()
    if fetch_site and fetch_site not in {"same-origin", "same-site", "none"}:
        raise ForbiddenException("Cross-site request rejected")
