"""Integration tests for login throttling and password-change session hygiene."""

from __future__ import annotations

import uuid

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.contracts import ChangePasswordRequest
from app.core.config.settings import settings
from app.core.database import redis as redis_module
from app.core.database.session import Base, get_db
from app.core.security.tokens import hash_password
from app.main import create_app
from app.models import User, UserRole

TEST_DB_URL = "sqlite+aiosqlite:///:memory:"


class FakeLoginFailures:
    def __init__(self, ttl: int = 120) -> None:
        self.counts: dict[str, int] = {}
        self.ttl = ttl

    async def get_login_failure(self, key: str) -> tuple[int, int]:
        count = self.counts.get(key, 0)
        return count, self.ttl if count else 0

    async def record_login_failures(
        self, keys: list[str], window_seconds: int
    ) -> list[tuple[int, int]]:
        results: list[tuple[int, int]] = []
        for key in keys:
            self.counts[key] = self.counts.get(key, 0) + 1
            results.append((self.counts[key], window_seconds))
        return results

    async def clear_login_failures(self, keys: list[str]) -> None:
        for key in keys:
            self.counts.pop(key, None)


@pytest.fixture
def fake_redis(monkeypatch) -> FakeLoginFailures:
    fake = FakeLoginFailures()
    monkeypatch.setattr(settings, "LOGIN_THROTTLE_ENABLED", True)
    monkeypatch.setattr(redis_module, "get_login_failure", fake.get_login_failure)
    monkeypatch.setattr(
        redis_module, "record_login_failures", fake.record_login_failures
    )
    monkeypatch.setattr(
        redis_module, "clear_login_failures", fake.clear_login_failures
    )
    return fake


@pytest_asyncio.fixture(scope="module")
async def engine():
    eng = create_async_engine(TEST_DB_URL, echo=False)
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield eng
    await eng.dispose()


@pytest_asyncio.fixture
async def db(engine) -> AsyncSession:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        yield session
        await session.rollback()


@pytest_asyncio.fixture
async def client(db: AsyncSession):
    app = create_app()

    async def _override_db():
        yield db

    app.dependency_overrides[get_db] = _override_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac


async def _seed_user(
    db: AsyncSession,
    email: str,
    password: str = "Pass1234",
    *,
    role: UserRole = UserRole.CUSTOMER,
) -> User:
    user = User(
        email=email,
        username=f"user_{uuid.uuid4().hex[:10]}",
        hashed_password=hash_password(password),
        full_name="Account Tester",
        role=role,
        is_active=True,
        is_email_verified=True,
    )
    db.add(user)
    await db.flush()
    return user


async def _login(client: AsyncClient, email: str, password: str):
    return await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )


class TestLoginThrottleEndpoint:
    @pytest.mark.asyncio
    async def test_failed_logins_are_generic_throttled_and_send_retry_after(
        self, client, db, fake_redis
    ):
        email = f"throttle_{uuid.uuid4().hex[:8]}@example.com"
        await _seed_user(db, email)

        for _ in range(settings.LOGIN_MAX_FAILED_ATTEMPTS):
            response = await _login(client, email, "WrongPass9")
            assert response.status_code == 401
            assert response.headers.get("cache-control") == "no-store"
            assert response.json()["error"]["message"] == "Invalid email or password"
            assert "refresh_token=" not in response.headers.get("set-cookie", "")

        blocked = await _login(client, email, "Pass1234")
        assert blocked.status_code == 429
        assert blocked.headers.get("retry-after") == "120"
        assert blocked.headers.get("cache-control") == "no-store"
        assert "refresh_token=" not in blocked.headers.get("set-cookie", "")
        body = blocked.json()["error"]
        assert body["code"] == "RATE_LIMIT_EXCEEDED"
        assert "Too many failed login attempts" in body["message"]

    @pytest.mark.asyncio
    async def test_unknown_email_uses_same_generic_failure_message(
        self, client, db, fake_redis
    ):
        email = f"missing_{uuid.uuid4().hex[:8]}@example.com"
        response = await _login(client, email, "WrongPass9")

        assert response.status_code == 401
        assert response.json()["error"]["message"] == "Invalid email or password"
        assert fake_redis.counts

    @pytest.mark.asyncio
    async def test_successful_login_resets_email_failures(self, client, db, fake_redis):
        email = f"reset_{uuid.uuid4().hex[:8]}@example.com"
        await _seed_user(db, email)
        for _ in range(2):
            failed = await _login(client, email, "WrongPass9")
            assert failed.status_code == 401

        success = await _login(client, email, "Pass1234")
        assert success.status_code == 200, success.text

        remaining = await _login(client, email, "WrongPass9")
        assert remaining.status_code == 401


class TestChangePasswordEndpoint:
    @pytest.mark.asyncio
    async def test_change_password_revokes_refresh_sessions_and_clears_cookie(
        self, client, db
    ):
        email = f"pwd_{uuid.uuid4().hex[:8]}@example.com"
        await _seed_user(db, email)
        login = await _login(client, email, "Pass1234")
        assert login.status_code == 200, login.text
        old_refresh_cookie = login.cookies.get("refresh_token")
        access_token = login.json()["access_token"]
        assert old_refresh_cookie

        changed = await client.post(
            "/api/v1/users/me/change-password",
            headers={"Authorization": f"Bearer {access_token}"},
            json={
                "current_password": "Pass1234",
                "new_password": "NewSecure9",
            },
        )
        assert changed.status_code == 204, changed.text
        assert changed.headers.get("cache-control") == "no-store"
        clear_header = changed.headers.get("set-cookie", "")
        assert "refresh_token=" in clear_header
        assert "Max-Age=0" in clear_header

        old_login = await _login(client, email, "Pass1234")
        assert old_login.status_code == 401
        new_login = await _login(client, email, "NewSecure9")
        assert new_login.status_code == 200, new_login.text

        client.cookies.clear()
        client.cookies.set(
            "refresh_token", old_refresh_cookie, domain="testserver", path="/api"
        )
        replay = await client.post("/api/v1/auth/refresh")
        assert replay.status_code == 401
        assert "Max-Age=0" in replay.headers.get("set-cookie", "")

    @pytest.mark.asyncio
    async def test_change_password_rejects_wrong_current_and_weak_new_password(
        self, client, db
    ):
        email = f"pwdreject_{uuid.uuid4().hex[:8]}@example.com"
        await _seed_user(db, email)
        login = await _login(client, email, "Pass1234")
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

        wrong_current = await client.post(
            "/api/v1/users/me/change-password",
            headers=headers,
            json={
                "current_password": "WrongPass9",
                "new_password": "NewSecure9",
            },
        )
        assert wrong_current.status_code == 422
        assert wrong_current.json()["error"]["code"] == "VALIDATION_ERROR"

        for weak_password in ("Short1", "lowercase1", "NOLOWERCASE", "NoDigitsHere"):
            weak = await client.post(
                "/api/v1/users/me/change-password",
                headers=headers,
                json={
                    "current_password": "Pass1234",
                    "new_password": weak_password,
                },
            )
            assert weak.status_code == 422, weak.text

        same = await client.post(
            "/api/v1/users/me/change-password",
            headers=headers,
            json={
                "current_password": "Pass1234",
                "new_password": "Pass1234",
            },
        )
        assert same.status_code == 422
        assert "must be different" in same.json()["error"]["message"]

    @pytest.mark.asyncio
    async def test_change_password_requires_authentication(self, client):
        response = await client.post(
            "/api/v1/users/me/change-password",
            json={
                "current_password": "Pass1234",
                "new_password": "NewSecure9",
            },
        )
        assert response.status_code == 401

    def test_change_password_schema_requires_strong_password(self):
        with pytest.raises(ValidationError):
            ChangePasswordRequest(
                current_password="Pass1234", new_password="alllowercase1"
            )
