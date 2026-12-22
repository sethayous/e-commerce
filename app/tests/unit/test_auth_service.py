"""
Unit tests for AuthService.
-----------------------------------------------------------------
These tests run with an in-memory SQLite database — no Docker
or external services required.

Run with:
    pytest app/tests/unit/test_auth_service.py -v
"""

import uuid
import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.database.session import Base
from app.core.exceptions.http import ConflictException, UnauthorizedException
from app.core.security.tokens import verify_password
from app.models import User, UserRole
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
