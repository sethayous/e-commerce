"""
Global exception handlers registered on the FastAPI application.

Ensures every unhandled exception returns the standard error envelope:
    { "error": { "code": "...", "message": "...", "details": {...} } }
"""

import logging
import traceback
from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.config.settings import settings

logger = logging.getLogger(__name__)


def _error_response(
    code: str,
    message: str,
    details: Any = None,
    status_code: int = 500,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"error": {"code": code, "message": message, "details": details or {}}},
        headers=headers,
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Register all exception handlers on the FastAPI application instance."""

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        # Our AppException subclasses pass a dict as `detail`
        headers = getattr(exc, "headers", None)
        if isinstance(exc.detail, dict):
            return JSONResponse(
                status_code=exc.status_code,
                content={"error": exc.detail},
                headers=headers,
            )
        return _error_response(
            code="HTTP_ERROR",
            message=str(exc.detail),
            status_code=exc.status_code,
            headers=headers,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        """Convert Pydantic v2 validation errors into the standard format."""
        errors = [
            {
                "field": " -> ".join(str(loc) for loc in err["loc"]),
                "message": err["msg"],
                "type": err["type"],
            }
            for err in exc.errors()
        ]
        return _error_response(
            code="VALIDATION_ERROR",
            message="Request validation failed",
            details={"fields": errors},
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(
        request: Request, exc: Exception
    ) -> JSONResponse:
        """Catch-all for unexpected errors. Hide internals in production."""
        logger.error(
            "Unhandled exception on %s %s: %s",
            request.method,
            request.url.path,
            exc,
            exc_info=True,
        )
        include_traceback = (
            settings.EXPOSE_TRACEBACKS
            and settings.APP_ENV in {"development", "test"}
        )
        details = (
            {
                "traceback": "".join(
                    traceback.format_exception(type(exc), exc, exc.__traceback__)
                )
            }
            if include_traceback
            else {}
        )
        return _error_response(
            code="INTERNAL_SERVER_ERROR",
            message="An unexpected error occurred",
            details=details,
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )
