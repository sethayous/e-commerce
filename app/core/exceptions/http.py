"""
Domain-specific HTTP exceptions.
All exceptions serialize to a consistent JSON shape:
    { "error": { "code": "...", "message": "...", "details": {...} } }
"""

from typing import Any

from fastapi import HTTPException, status


class AppException(HTTPException):
    """Base for all application HTTP exceptions."""

    error_code: str = "APP_ERROR"

    def __init__(
        self,
        message: str,
        status_code: int = status.HTTP_500_INTERNAL_SERVER_ERROR,
        details: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(
            status_code=status_code,
            detail={
                "code": self.error_code,
                "message": message,
                "details": details or {},
            },
            headers=headers,
        )


class NotFoundException(AppException):
    error_code = "NOT_FOUND"

    def __init__(self, resource: str = "Resource", identifier: Any = None) -> None:
        msg = f"{resource} not found"
        if identifier is not None:
            msg = f"{resource} '{identifier}' not found"
        super().__init__(message=msg, status_code=status.HTTP_404_NOT_FOUND)


class UnauthorizedException(AppException):
    error_code = "UNAUTHORIZED"

    def __init__(self, message: str = "Authentication required") -> None:
        super().__init__(message=message, status_code=status.HTTP_401_UNAUTHORIZED)


class RefreshTokenReuseException(UnauthorizedException):
    """Malformed or already-rotated refresh token was replayed."""

    def __init__(self) -> None:
        super().__init__("Invalid or revoked refresh token")


class ForbiddenException(AppException):
    error_code = "FORBIDDEN"

    def __init__(self, message: str = "Access denied") -> None:
        super().__init__(message=message, status_code=status.HTTP_403_FORBIDDEN)


class ConflictException(AppException):
    error_code = "CONFLICT"

    def __init__(self, message: str) -> None:
        super().__init__(message=message, status_code=status.HTTP_409_CONFLICT)


class ValidationException(AppException):
    error_code = "VALIDATION_ERROR"

    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(
            message=message,
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            details=details,
        )


class PaymentException(AppException):
    error_code = "PAYMENT_ERROR"

    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(
            message=message,
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            details=details,
        )


class InsufficientStockException(AppException):
    error_code = "INSUFFICIENT_STOCK"

    def __init__(self, product_name: str, available: int) -> None:
        super().__init__(
            message=f"Insufficient stock for '{product_name}'. Only {available} units available.",
            status_code=status.HTTP_409_CONFLICT,
            details={"available_stock": available},
        )


class RateLimitException(AppException):
    error_code = "RATE_LIMIT_EXCEEDED"

    def __init__(
        self,
        message: str = "Too many requests. Please slow down.",
        *,
        retry_after: int | None = None,
    ) -> None:
        headers = (
            {"Retry-After": str(max(1, retry_after))}
            if retry_after is not None
            else None
        )
        super().__init__(
            message=message,
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            headers=headers,
        )
