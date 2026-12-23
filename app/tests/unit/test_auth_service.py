"""
Unit tests for AuthService.
-----------------------------------------------------------------
These tests run with an in-memory SQLite database — no Docker
or external services required.

Run with:
    pytest app/tests/unit/test_auth_service.py -v
"""

import hashlib
import uuid
from datetime import UTC, datetime, timedelta

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.database.session import Base
from app.core.exceptions.http import (
    ConflictException,
    RefreshTokenReuseException,
    UnauthorizedException,
)
from app.core.security.tokens import verify_password
from app.models import RefreshToken, User, UserRole
from app.schemas import LoginRequest, RegisterRequest
from app.services.auth_service import AuthService

# Use SQLite in-memory — same DB used for every test in this file
TEST_DB_URL = "sqlite+aiosqlite:///:memory:"


# ── Shared DB fixtures ────────────────────────────────────────────────────────

@pytest_asyncio.fixture(scope="module")
async def engine():
    """Create all tables once for the test module."""
    eng = create_async_engine(TEST_DB_URL, echo=False)
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield eng
    await eng.dispose()


@pytest_asyncio.fixture
async def db(engine) -> AsyncSession:
    """
    Per-test database session.
    Rolls back after every test so each test starts with a clean state.
    """
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        yield session
        await session.rollback()


# ── Helpers ───────────────────────────────────────────────────────────────────

def _email() -> str:
    """Generate a unique email so tests don't clash."""
    return f"user_{uuid.uuid4().hex[:8]}@test.com"


def _reg_payload(**overrides) -> RegisterRequest:
    return RegisterRequest(
        email=overrides.get("email", _email()),
        username=overrides.get("username", uuid.uuid4().hex[:10]),
        password=overrides.get("password", "SecurePass1"),
        full_name=overrides.get("full_name", "Test User"),
    )


async def _row_for(db: AsyncSession, token: str) -> RefreshToken:
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    result = await db.execute(
        select(RefreshToken).where(RefreshToken.token_hash == token_hash)
    )
    return result.scalar_one()


# ═════════════════════════════════════════════════════════════════════════════
# Registration tests
# ═════════════════════════════════════════════════════════════════════════════

class TestRegistration:
    @pytest.mark.asyncio
    async def test_register_creates_user_and_returns_tokens(self, db):
        """Happy path: registration persists the user and login issues tokens."""
        service = AuthService(db)
        payload = _reg_payload()
        user = await service.register(payload)
        tokens = await service.login(
            LoginRequest(email=payload.email, password=payload.password)
        )

        assert user.email == payload.email
        assert tokens.access_token, "access_token should not be empty"
        assert tokens.refresh_token, "refresh_token should not be empty"
        assert tokens.token_type == "bearer"

    @pytest.mark.asyncio
    async def test_register_hashes_password(self, db):
        """The stored password must be hashed, not plain text."""
        from sqlalchemy import select
        service = AuthService(db)
        payload = _reg_payload()
        await service.register(payload)

        # Fetch the user directly from DB and check the hash
        result = await db.execute(select(User).where(User.email == payload.email))
        user = result.scalar_one()
        assert user.hashed_password != payload.password, "Password stored in plain text!"
        assert verify_password(payload.password, user.hashed_password)

    @pytest.mark.asyncio
    async def test_register_default_role_is_customer(self, db):
        """Newly registered users default to the CUSTOMER role."""
        from sqlalchemy import select
        service = AuthService(db)
        payload = _reg_payload()
        await service.register(payload)

        result = await db.execute(select(User).where(User.email == payload.email))
        user = result.scalar_one()
        assert user.role == UserRole.CUSTOMER

    @pytest.mark.asyncio
    async def test_register_duplicate_email_raises_conflict(self, db):
        """Trying to register the same email twice should raise ConflictException."""
        service = AuthService(db)
        payload = _reg_payload()
        await service.register(payload)

        duplicate = _reg_payload(email=payload.email, username="different_username")
        with pytest.raises(ConflictException):
            await service.register(duplicate)

    @pytest.mark.asyncio
    async def test_register_duplicate_username_raises_conflict(self, db):
        """Duplicate username (different email) should also raise ConflictException."""
        service = AuthService(db)
        p1 = _reg_payload()
        await service.register(p1)

        p2 = _reg_payload(username=p1.username)
        with pytest.raises(ConflictException):
            await service.register(p2)


# ═════════════════════════════════════════════════════════════════════════════
# Login tests
# ═════════════════════════════════════════════════════════════════════════════

class TestLogin:
    @pytest_asyncio.fixture
    async def registered_user(self, db):
        """Create a registered user for login tests."""
        service = AuthService(db)
        payload = _reg_payload(email="login_test@example.com",
                               username="login_test_user")
        await service.register(payload)
        return payload

    @pytest.mark.asyncio
    async def test_login_with_correct_credentials(self, db, registered_user):
        """Valid email + password should return valid tokens."""
        service = AuthService(db)
        tokens = await service.login(
            LoginRequest(email=registered_user.email,
                         password=registered_user.password)
        )
        assert tokens.access_token
        assert tokens.refresh_token
        assert tokens.token_type == "bearer"

    @pytest.mark.asyncio
    async def test_login_wrong_password_raises_unauthorized(self, db, registered_user):
        """Wrong password should raise UnauthorizedException (not expose detail)."""
        service = AuthService(db)
        with pytest.raises(UnauthorizedException):
            await service.login(
                LoginRequest(email=registered_user.email, password="WrongPass1")
            )

    @pytest.mark.asyncio
    async def test_login_unknown_email_raises_unauthorized(self, db):
        """Unknown email should raise the same error as wrong password (no user enumeration)."""
        service = AuthService(db)
        with pytest.raises(UnauthorizedException):
            await service.login(
                LoginRequest(email="nobody@nowhere.com", password="AnyPass1")
            )

    @pytest.mark.asyncio
    async def test_login_inactive_user_raises_unauthorized(self, db):
        """Deactivated accounts cannot log in."""
        from sqlalchemy import select
        # Register and then deactivate the account
        service = AuthService(db)
        payload = _reg_payload()
        await service.register(payload)

        result = await db.execute(select(User).where(User.email == payload.email))
        user = result.scalar_one()
        user.is_active = False
        db.add(user)
        await db.flush()

        with pytest.raises(UnauthorizedException):
            await service.login(
                LoginRequest(email=payload.email, password=payload.password)
            )


# ═════════════════════════════════════════════════════════════════════════════
# Refresh token rotation, family revocation, and reuse detection
# ═════════════════════════════════════════════════════════════════════════════

class TestRefreshRotation:
    @pytest_asyncio.fixture
    async def user_and_tokens(self, db):
        service = AuthService(db)
        payload = _reg_payload()
        user = await service.register(payload)
        tokens = await service.login(
            LoginRequest(email=payload.email, password=payload.password)
        )
        return user, payload, tokens

    @pytest.mark.asyncio
    async def test_refresh_rotates_token_within_same_family(self, db, user_and_tokens):
        user, _, tokens = user_and_tokens
        service = AuthService(db)

        old_row = await _row_for(db, tokens.refresh_token)
        rotated = await service.refresh(tokens.refresh_token)
        new_row = await _row_for(db, rotated.refresh_token)
        await db.refresh(old_row)

        assert rotated.access_token
        assert rotated.refresh_token != tokens.refresh_token
        assert new_row.family_id == old_row.family_id
        assert old_row.revoked is True
        assert new_row.revoked is False
        assert new_row.id != old_row.id

    @pytest.mark.asyncio
    async def test_replaying_rotated_token_revokes_entire_family(
        self, db, user_and_tokens
    ):
        _, _, tokens = user_and_tokens
        service = AuthService(db)
        rotated = await service.refresh(tokens.refresh_token)

        with pytest.raises(RefreshTokenReuseException) as exc_info:
            await service.refresh(tokens.refresh_token)
        assert isinstance(exc_info.value, UnauthorizedException)

        new_row = await _row_for(db, rotated.refresh_token)
        await db.refresh(new_row)
        assert new_row.revoked is True

        with pytest.raises(UnauthorizedException):
            await service.refresh(rotated.refresh_token)

    @pytest.mark.asyncio
    async def test_separate_logins_use_distinct_families(self, db, user_and_tokens):
        user, payload, first = user_and_tokens
        service = AuthService(db)
        second = await service.login(
            LoginRequest(email=payload.email, password=payload.password)
        )
        first_row = await _row_for(db, first.refresh_token)
        second_row = await _row_for(db, second.refresh_token)

        assert first_row.family_id != second_row.family_id

        rotated_first = await service.refresh(first.refresh_token)
        rotated_first_row = await _row_for(db, rotated_first.refresh_token)
        await service.revoke_session(user.id, first_row.id)
        await db.refresh(first_row)
        await db.refresh(rotated_first_row)
        assert first_row.revoked is True
        assert rotated_first_row.revoked is True

        rotated_second = await service.refresh(second.refresh_token)
        assert rotated_second.refresh_token

    @pytest.mark.asyncio
    async def test_logout_revokes_rotated_family(self, db, user_and_tokens):
        _, _, tokens = user_and_tokens
        service = AuthService(db)
        rotated = await service.refresh(tokens.refresh_token)

        await service.logout(tokens.refresh_token)

        new_row = await _row_for(db, rotated.refresh_token)
        await db.refresh(new_row)
        assert new_row.revoked is True
        with pytest.raises(UnauthorizedException):
            await service.refresh(rotated.refresh_token)

    @pytest.mark.asyncio
    async def test_expired_stored_token_is_rejected(self, db, user_and_tokens):
        _, _, tokens = user_and_tokens
        service = AuthService(db)
        row = await _row_for(db, tokens.refresh_token)
        row.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        db.add(row)
        await db.flush()

        with pytest.raises(UnauthorizedException):
            await service.refresh(tokens.refresh_token)

    @pytest.mark.asyncio
    async def test_logout_all_devices_revokes_all_tokens(self, db, user_and_tokens):
        user, _, tokens = user_and_tokens
        service = AuthService(db)

        await service.logout_all_devices(user.id)

        row = await _row_for(db, tokens.refresh_token)
        await db.refresh(row)
        assert row.revoked is True
        assert await service.list_active_sessions(user.id) == []
