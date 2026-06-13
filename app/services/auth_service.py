"""
Authentication service.

Orchestrates user registration, login, token refresh, and logout.
Uses repository pattern – no direct ORM queries here.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta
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
from app.models import RefreshToken, User, UserRole
from app.repositories.user_repository import UserRepository
from app.schemas import LoginRequest, RegisterRequest, TokenResponse


def _hash_token(token: str) -> str:
    """Store a SHA-256 hash of the refresh token, not the raw JWT."""
    return hashlib.sha256(token.encode()).hexdigest()


class AuthService:
    def __init__(self, db: AsyncSession) -> None:
        self._db = db
        self._user_repo = UserRepository(db)

    async def register(self, payload: RegisterRequest) -> User:
        """
        Create a new customer account.
        Raises ConflictException if email or username is taken.
        """
        if await self._user_repo.email_exists(payload.email):
            raise ConflictException(f"Email '{payload.email}' is already registered")
        if await self._user_repo.username_exists(payload.username):
            raise ConflictException(f"Username '{payload.username}' is already taken")

        user = await self._user_repo.create(
            email=payload.email.lower(),
            username=payload.username,
            hashed_password=hash_password(payload.password),
            full_name=payload.full_name,
            phone=payload.phone,
            role=UserRole.CUSTOMER,
        )
        # TODO: dispatch email_verification task via Celery
        return user

    async def login(
        self,
        payload: LoginRequest,
        user_agent: str | None = None,
        ip_address: str | None = None,
    ) -> TokenResponse:
        """
        Authenticate with email + password.
        Returns a fresh access + refresh token pair.
        """
        user = await self._user_repo.get_by_email(payload.email)
        if not user or not verify_password(payload.password, user.hashed_password):
            # Constant-time failure – don't reveal which field is wrong
            raise UnauthorizedException("Invalid email or password")

        if not user.is_active:
            raise UnauthorizedException("Account is disabled")

        tokens = await self._issue_tokens(
            user, user_agent=user_agent, ip_address=ip_address
        )

        # Update last login timestamp
        await self._user_repo.update(user, last_login_at=datetime.now(UTC))

        return tokens

    async def refresh(self, refresh_token: str) -> TokenResponse:
        """
        Exchange a valid refresh token for a new access + refresh pair.
        Implements token rotation: old token is revoked on use.
        """
        payload = decode_token(refresh_token, expected_type=TokenType.REFRESH)

        token_hash = _hash_token(refresh_token)
        stored = await self._get_refresh_token(token_hash)

        if not stored or stored.revoked:
            raise UnauthorizedException("Invalid or revoked refresh token")
        if stored.expires_at < datetime.now(UTC):
            raise UnauthorizedException("Refresh token has expired")

        user = await self._user_repo.get_by_id(payload.user_id)
        if not user or not user.is_active:
            raise UnauthorizedException("User not found or inactive")

        # Revoke old token (rotation)
        stored.revoked = True
        self._db.add(stored)

        return await self._issue_tokens(user)

    async def logout(self, refresh_token: str) -> None:
        """Revoke the given refresh token."""
        token_hash = _hash_token(refresh_token)
        stored = await self._get_refresh_token(token_hash)
        if stored:
            stored.revoked = True
            self._db.add(stored)

    async def logout_all_devices(self, user_id: UUID) -> None:
        """Revoke all refresh tokens for a user (force sign-out everywhere)."""
        from sqlalchemy import update

        from app.models import RefreshToken

        await self._db.execute(
            update(RefreshToken)
            .where(RefreshToken.user_id == user_id, RefreshToken.revoked)
            .values(revoked=True)
        )

    # ── Private helpers ───────────────────────────────────────────────────────
    async def _issue_tokens(
        self,
        user: User,
        user_agent: str | None = None,
        ip_address: str | None = None,
    ) -> TokenResponse:
        access_token = create_access_token(user.id, role=user.role)
        refresh_token = create_refresh_token(user.id)

        # Persist hashed refresh token
        token_record = RefreshToken(
            user_id=user.id,
            token_hash=_hash_token(refresh_token),
            expires_at=datetime.now(UTC)
            + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
            user_agent=user_agent,
            ip_address=ip_address,
        )
        self._db.add(token_record)
        await self._db.flush()

        return TokenResponse(
            access_token=access_token,
            refresh_token=refresh_token,
            token_type="bearer",
            expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        )

    async def _get_refresh_token(self, token_hash: str) -> RefreshToken | None:
        from sqlalchemy import select

        result = await self._db.execute(
            select(RefreshToken).where(RefreshToken.token_hash == token_hash)
        )
        return result.scalar_one_or_none()
