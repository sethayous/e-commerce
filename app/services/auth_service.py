"""Authentication orchestration.

The service owns authentication business rules while repositories own database
queries. Methods flush changes but never commit or roll back; the request/unit
of work owns the transaction.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config.settings import settings
from app.core.exceptions.http import ConflictException, UnauthorizedException
from app.core.security.tokens import (
    TokenType,
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.models.auth.refresh_token import RefreshToken
from app.models.auth.user import User
from app.models.enums.user import UserRole
from app.repositories.refresh_token_repository import RefreshTokenRepository
from app.repositories.user_repository import UserRepository
from app.schemas.auth import LoginRequest, RegisterRequest, TokenResponse


def _hash_token(token: str) -> str:
    """Return a stable one-way hash for refresh-token persistence."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _payload_user_id(payload: Any) -> UUID:
    """Read a user identifier from common decoded-token payload shapes."""
    raw = (
        getattr(payload, "user_id", None)
        or getattr(payload, "sub", None)
        or (payload.get("user_id") if isinstance(payload, dict) else None)
        or (payload.get("sub") if isinstance(payload, dict) else None)
    )
    if raw is None:
        raise UnauthorizedException("Refresh token is missing a user identifier")
    try:
        return raw if isinstance(raw, UUID) else UUID(str(raw))
    except (TypeError, ValueError) as exc:
        raise UnauthorizedException(
            "Refresh token contains an invalid user identifier"
        ) from exc


class AuthService:
    """Register users and manage refresh-token rotation/revocation."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db
        self._users = UserRepository(db)
        self._tokens = RefreshTokenRepository(db)

    async def register(self, payload: RegisterRequest) -> User:
        email = str(payload.email).strip().lower()
        username = payload.username.strip()

        if await self._users.email_exists(email):
            raise ConflictException(f"Email '{email}' is already registered")
        if await self._users.username_exists(username):
            raise ConflictException(f"Username '{username}' is already taken")

        return await self._users.create(
            email=email,
            username=username,
            hashed_password=hash_password(payload.password),
            full_name=payload.full_name.strip(),
            phone=payload.phone.strip() if payload.phone else None,
            role=UserRole.CUSTOMER,
        )

    async def login(
        self,
        payload: LoginRequest,
        user_agent: str | None = None,
        ip_address: str | None = None,
    ) -> TokenResponse:
        user = await self._users.get_by_email(str(payload.email))
        if user is None or not verify_password(payload.password, user.hashed_password):
            raise UnauthorizedException("Invalid email or password")
        if not user.is_active:
            raise UnauthorizedException("Account is disabled")

        tokens = await self._issue_tokens(
            user,
            user_agent=user_agent,
            ip_address=ip_address,
        )
        await self._users.update(
            user,
            last_login_at=datetime.now(UTC),
            refresh=False,
        )
        return tokens

    async def refresh(
        self,
        refresh_token: str,
        *,
        user_agent: str | None = None,
        ip_address: str | None = None,
    ) -> TokenResponse:
        payload = decode_token(
            refresh_token,
            expected_type=TokenType.REFRESH,
        )
        user_id = _payload_user_id(payload)
        now = datetime.now(UTC)

        stored = await self._tokens.get_by_hash(
            _hash_token(refresh_token),
            active_only=True,
            now=now,
            for_update=True,
        )
        if stored is None or stored.user_id != user_id:
            raise UnauthorizedException("Invalid or revoked refresh token")

        user = await self._users.get_by_id(user_id)
        if user is None or not user.is_active:
            raise UnauthorizedException("User not found or inactive")

        await self._tokens.revoke(stored.id)
        return await self._issue_tokens(
            user,
            user_agent=user_agent or stored.user_agent,
            ip_address=ip_address or stored.ip_address,
        )

    async def logout(self, refresh_token: str) -> None:
        stored = await self._tokens.get_by_hash(
            _hash_token(refresh_token),
            for_update=True,
        )
        if stored is not None and not stored.revoked:
            await self._tokens.revoke(stored.id)

    async def logout_all_devices(self, user_id: UUID) -> None:
        await self._tokens.revoke_all_for_user(user_id)

    async def list_active_sessions(self, user_id: UUID) -> list[RefreshToken]:
        return await self._tokens.list_active_for_user(user_id)

    async def revoke_session(self, user_id: UUID, token_id: UUID) -> None:
        token = await self._tokens.get_by_id(token_id, for_update=True)
        if token is None or token.user_id != user_id:
            return
        await self._tokens.revoke(token.id)

    async def _issue_tokens(
        self,
        user: User,
        *,
        user_agent: str | None = None,
        ip_address: str | None = None,
    ) -> TokenResponse:
        access_token = create_access_token(user.id, role=user.role)
        refresh_token = create_refresh_token(user.id)

        expire_days = int(getattr(settings, "REFRESH_TOKEN_EXPIRE_DAYS", 30))
        access_minutes = int(getattr(settings, "ACCESS_TOKEN_EXPIRE_MINUTES", 30))

        await self._tokens.create(
            user_id=user.id,
            token_hash=_hash_token(refresh_token),
            expires_at=datetime.now(UTC) + timedelta(days=expire_days),
            user_agent=user_agent[:500] if user_agent else None,
            ip_address=ip_address[:45] if ip_address else None,
        )

        return TokenResponse(
            access_token=access_token,
            refresh_token=refresh_token,
            token_type="bearer",
            expires_in=access_minutes * 60,
        )
