"""
Security utilities: JWT token management, password hashing, token verification.

Password hashing strategy:
  - Docker/production: bcrypt via passlib (Python 3.12 container, wheels available)
  - Local Windows dev:  argon2 via passlib (pure-Python fallback for Python 3.14)
  Both produce passlib-compatible hashes so they interoperate fine.
"""

from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4

from jose import JWTError, jwt
from pwdlib import PasswordHash

from app.core.config.settings import settings
from app.core.exceptions.http import UnauthorizedException

# ── Password hashing ──────────────────────────────────────────────────────────
# Try bcrypt first (available in Docker/Linux). Fall back to argon2 for
# local Windows dev where bcrypt wheels may not be available on Python 3.14.


password_hash = PasswordHash.recommended()


def hash_password(password: str) -> str:
    return password_hash.hash(password)


def verify_password(
    password: str,
    hashed: str,
) -> bool:
    return password_hash.verify(
        password,
        hashed,
    )


# ── Token types ───────────────────────────────────────────────────────────────
class TokenType(StrEnum):
    ACCESS = "access"
    REFRESH = "refresh"
    EMAIL_VERIFY = "email_verify"
    PASSWORD_RESET = "password_reset"


# ── Token payload ─────────────────────────────────────────────────────────────
class TokenPayload:
    """Parsed and validated JWT payload."""

    def __init__(self, sub: str, token_type: TokenType, role: str, **extra: Any):
        self.sub = sub
        self.token_type = token_type
        self.role = role
        self.extra = extra

    @property
    def user_id(self) -> UUID:
        return UUID(self.sub)


# ── Token creation ────────────────────────────────────────────────────────────
def _create_token(
    subject: str | UUID,
    token_type: TokenType,
    expires_delta: timedelta,
    additional_claims: dict[str, Any] | None = None,
) -> str:
    now = datetime.now(UTC)
    claims: dict[str, Any] = {
        "sub": str(subject),
        "type": token_type,
        "iat": now,
        "exp": now + expires_delta,
        "jti": str(uuid4()),
    }
    if additional_claims:
        claims.update(additional_claims)
    return jwt.encode(
        claims, settings.SECRET_KEY.get_secret_value(), algorithm=settings.JWT_ALGORITHM
    )


def create_access_token(
    user_id: UUID,
    role: str,
    token_version: int = 0,
) -> str:
    return _create_token(
        subject=user_id,
        token_type=TokenType.ACCESS,
        expires_delta=timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES),
        additional_claims={"role": role, "ver": token_version},
    )


def create_refresh_token(user_id: UUID) -> str:
    return _create_token(
        subject=user_id,
        token_type=TokenType.REFRESH,
        expires_delta=timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
    )


def create_email_verification_token(user_id: UUID) -> str:
    return _create_token(
        subject=user_id,
        token_type=TokenType.EMAIL_VERIFY,
        expires_delta=timedelta(hours=24),
    )


def create_password_reset_token(user_id: UUID) -> str:
    return _create_token(
        subject=user_id,
        token_type=TokenType.PASSWORD_RESET,
        expires_delta=timedelta(hours=1),
    )


# ── Token decoding ────────────────────────────────────────────────────────────
def decode_token(token: str, expected_type: TokenType) -> TokenPayload:
    """
    Decode and validate a JWT token.
    Raises UnauthorizedException on failure.
    """
    try:
        payload = jwt.decode(
            token,
            settings.SECRET_KEY.get_secret_value(),
            algorithms=[settings.JWT_ALGORITHM],
        )
    except JWTError:
        raise UnauthorizedException("Invalid or expired token")

    token_type = payload.get("type")
    if token_type != expected_type:
        raise UnauthorizedException(f"Expected {expected_type} token, got {token_type}")

    sub = payload.get("sub")
    if not sub:
        raise UnauthorizedException("Token missing subject claim")

    reserved_claims = {"sub", "type", "role", "iat", "exp", "jti"}
    extra_claims = {
        key: value for key, value in payload.items() if key not in reserved_claims
    }
    return TokenPayload(
        sub=sub,
        token_type=TokenType(token_type),
        role=payload.get("role", "customer"),
        **extra_claims,
    )
