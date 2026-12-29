"""
FastAPI dependency injection for authentication and role-based access control.

Usage:
    # Require any authenticated user
    @router.get("/me")
    async def get_me(current_user: CurrentUser):
        ...

    # Require admin role
    @router.delete("/users/{id}")
    async def delete_user(current_user: AdminUser):
        ...
"""

from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database.session import get_db
from app.core.exceptions.http import ForbiddenException, UnauthorizedException
from app.core.security.tokens import TokenPayload, TokenType, decode_token
from app.models import UserRole
from app.models.auth.user import User
from app.repositories.user_repository import UserRepository

# Bearer token extractor – returns None instead of auto-raising 401
_bearer = HTTPBearer(auto_error=False)


async def _authenticate_credentials(
    credentials: HTTPAuthorizationCredentials | None,
    db: AsyncSession,
) -> User | None:
    if credentials is None:
        return None

    payload: TokenPayload = decode_token(
        credentials.credentials, expected_type=TokenType.ACCESS
    )
    repo = UserRepository(db)
    user = await repo.get_by_id(payload.user_id)

    if not user:
        raise UnauthorizedException("User not found")
    if not user.is_active:
        raise UnauthorizedException("Account is disabled")

    token_version = payload.extra.get("ver")
    if (
        isinstance(token_version, bool)
        or not isinstance(token_version, int)
        or token_version != user.token_version
    ):
        raise UnauthorizedException("Access token has been revoked")

    return user


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    db: AsyncSession = Depends(get_db),
):
    """
    Validate the Bearer token and return the authenticated User model.
    Raises 401 if token is missing, invalid, or user does not exist.
    """
    user = await _authenticate_credentials(credentials, db)
    if user is None:
        raise UnauthorizedException("Authentication required")
    return user


async def get_optional_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    db: AsyncSession = Depends(get_db),
) -> User | None:
    """Return the authenticated user when a Bearer token is present."""
    return await _authenticate_credentials(credentials, db)


def require_roles(*roles: UserRole):
    """
    Dependency factory that enforces role-based access control.

    Usage:
        @router.post("/products")
        async def create(
            payload: ProductCreate,
            current_user = Depends(require_roles(UserRole.VENDOR, UserRole.ADMIN)),
        ):
    """

    async def _check(user=Depends(get_current_user)):
        if user.role not in roles:
            raise ForbiddenException(
                f"Access denied. Required roles: {[r.value for r in roles]}"
            )
        return user

    return _check


# ── Annotated shorthand types ─────────────────────────────────────────────────
CurrentUser = Annotated[
    User,
    Depends(get_current_user),
]
OptionalCurrentUser = Annotated[
    User | None,
    Depends(get_optional_current_user),
]
AdminUser = Annotated[
    User,
    Depends(
        require_roles(
            UserRole.ADMIN,
            UserRole.SUPER_ADMIN,
        )
    ),
]
VendorUser = Annotated[
    User,
    Depends(
        require_roles(
            UserRole.VENDOR,
            UserRole.ADMIN,
            UserRole.SUPER_ADMIN,
        )
    ),
]
CustomerUser = Annotated[
    User,
    Depends(require_roles(UserRole.CUSTOMER)),
]
SuperAdminUser = Annotated[
    User,
    Depends(require_roles(UserRole.SUPER_ADMIN)),
]
