"""Authentication orchestration.

The service owns authentication business rules while repositories own database
queries. Methods flush changes but never commit or roll back; the request/unit
of work owns the transaction. The one security-sensitive exception is refresh
token reuse detection: the reuse exception is caught by the auth router, which
commits the family revocation before returning a 401 response.
"""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config.settings import settings
from app.core.exceptions.http import (
    ConflictException,
    RefreshTokenReuseException,
    UnauthorizedException,
)
from app.core.security.login_throttle import (
    build_login_throttle_keys,
    clear_email_failures,
    enforce_login_throttle,
    record_login_failure,
)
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
from app.schemas.auth import LoginRequest, RegisterRequest

logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def _dummy_password_hash() -> str:
    """Hash used to keep unknown-email login timing comparable to real users."""
    return hash_password(uuid4().hex)


@dataclass(frozen=True, slots=True)
class TokenPair:
    """Issued access token plus the rotating refresh token for the cookie."""

    access_token: str
    refresh_token: str
    token_type: str
    expires_in: int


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


def _is_expired(expires_at: datetime, now: datetime) -> bool:
    """Compare timestamps safely for both aware PostgreSQL and naive SQLite."""
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    return expires_at <= now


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
    ) -> TokenPair:
        normalized_email = str(payload.email).strip().lower()
        throttle_keys = build_login_throttle_keys(normalized_email, ip_address)
        await enforce_login_throttle(throttle_keys)

        user = await self._users.get_by_email(normalized_email)
        stored_hash = (
            user.hashed_password if user is not None else _dummy_password_hash()
        )
        password_valid = verify_password(payload.password, stored_hash)
        if user is None or not password_valid:
            await record_login_failure(throttle_keys)
            raise UnauthorizedException("Invalid email or password")
        if not user.is_active:
            raise UnauthorizedException("Account is disabled")
        await clear_email_failures(throttle_keys)

        tokens = await self._issue_tokens(
            user,
            family_id=uuid4(),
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
    ) -> TokenPair:
        payload = decode_token(
            refresh_token,
            expected_type=TokenType.REFRESH,
        )
        user_id = _payload_user_id(payload)
        now = datetime.now(UTC)

        stored = await self._tokens.get_by_hash(
            _hash_token(refresh_token),
            for_update=True,
        )
        if stored is None or stored.user_id != user_id:
            raise UnauthorizedException("Invalid or revoked refresh token")

        if stored.revoked:
            await self._tokens.revoke_family(
                stored.family_id,
                user_id=stored.user_id,
            )
            await self._bump_token_version(stored.user_id)
            logger.warning(
                "Refresh token reuse detected for user %s; revoked family %s",
                stored.user_id,
                stored.family_id,
            )
            raise RefreshTokenReuseException()

        if _is_expired(stored.expires_at, now):
            raise UnauthorizedException("Invalid or revoked refresh token")

        user = await self._users.get_by_id(user_id)
        if user is None or not user.is_active:
            raise UnauthorizedException("User not found or inactive")

        await self._tokens.revoke(stored.id)
        return await self._issue_tokens(
            user,
            family_id=stored.family_id,
            user_agent=user_agent or stored.user_agent,
            ip_address=ip_address or stored.ip_address,
        )

    async def _bump_token_version(self, user_id: UUID) -> None:
        """Advance the per-user access-token version, revoking issued tokens."""
        user = await self._users.get_by_id(user_id)
        if user is not None:
            await self._users.update(
                user,
                token_version=user.token_version + 1,
                refresh=False,
            )

    async def logout(self, refresh_token: str) -> None:
        stored = await self._tokens.get_by_hash(
            _hash_token(refresh_token),
            for_update=True,
        )
        if stored is not None:
            await self._tokens.revoke_family(
                stored.family_id,
                user_id=stored.user_id,
            )
            await self._bump_token_version(stored.user_id)

    async def logout_all_devices(self, user_id: UUID) -> None:
        await self._tokens.revoke_all_for_user(user_id)
        await self._bump_token_version(user_id)

    async def list_active_sessions(self, user_id: UUID) -> list[RefreshToken]:
        return await self._tokens.list_active_for_user(user_id)

    async def revoke_session(self, user_id: UUID, token_id: UUID) -> None:
        token = await self._tokens.get_by_id(token_id, for_update=True)
        if token is None or token.user_id != user_id:
            return
        await self._tokens.revoke_family(token.family_id, user_id=user_id)
        await self._bump_token_version(user_id)

    async def _issue_tokens(
        self,
        user: User,
        *,
        family_id: UUID,
        user_agent: str | None = None,
        ip_address: str | None = None,
    ) -> TokenPair:
        access_token = create_access_token(
            user.id,
            role=user.role,
            token_version=user.token_version,
        )
        refresh_token = create_refresh_token(user.id)

        expire_days = int(getattr(settings, "REFRESH_TOKEN_EXPIRE_DAYS", 30))
        access_minutes = int(getattr(settings, "ACCESS_TOKEN_EXPIRE_MINUTES", 30))

        await self._tokens.create(
            user_id=user.id,
            family_id=family_id,
            token_hash=_hash_token(refresh_token),
            expires_at=datetime.now(UTC) + timedelta(days=expire_days),
            user_agent=user_agent[:500] if user_agent else None,
            ip_address=ip_address[:45] if ip_address else None,
        )

        return TokenPair(
            access_token=access_token,
            refresh_token=refresh_token,
            token_type="bearer",
            expires_in=access_minutes * 60,
        )
