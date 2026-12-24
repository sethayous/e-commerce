"""Unit tests for failed-login throttling and auth service integration."""

from __future__ import annotations

import hashlib
import uuid

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config.settings import settings
from app.core.database import redis as redis_module
from app.core.database.session import Base
from app.core.exceptions.http import RateLimitException, UnauthorizedException
from app.core.security.login_throttle import (
    build_login_throttle_keys,
    clear_email_failures,
    enforce_login_throttle,
    record_login_failure,
)
from app.models import User
from app.schemas import LoginRequest, RegisterRequest
from app.services import auth_service as auth_service_module
from app.services.auth_service import AuthService

TEST_DB_URL = "sqlite+aiosqlite:///:memory:"


class FakeLoginFailures:
    def __init__(self, ttl: int = 120) -> None:
        self.counts: dict[str, int] = {}
        self.ttl = ttl
        self.recorded: list[list[str]] = []
        self.cleared: list[list[str]] = []

    async def get_login_failure(self, key: str) -> tuple[int, int]:
        count = self.counts.get(key, 0)
        return count, self.ttl if count else 0

    async def record_login_failures(
        self, keys: list[str], window_seconds: int
    ) -> list[tuple[int, int]]:
        self.recorded.append(list(keys))
        results: list[tuple[int, int]] = []
        for key in keys:
            self.counts[key] = self.counts.get(key, 0) + 1
            results.append((self.counts[key], window_seconds))
        return results

    async def clear_login_failures(self, keys: list[str]) -> None:
        self.cleared.append(list(keys))
        for key in keys:
            self.counts.pop(key, None)


@pytest.fixture
def fake_redis(monkeypatch) -> FakeLoginFailures:
    fake = FakeLoginFailures()
    monkeypatch.setattr(settings, "LOGIN_THROTTLE_ENABLED", True)
    monkeypatch.setattr(settings, "LOGIN_MAX_FAILED_ATTEMPTS", 5)
    monkeypatch.setattr(settings, "LOGIN_IP_MAX_FAILED_ATTEMPTS", 20)
    monkeypatch.setattr(settings, "LOGIN_FAILED_WINDOW_SECONDS", 900)
    monkeypatch.setattr(redis_module, "get_login_failure", fake.get_login_failure)
    monkeypatch.setattr(
        redis_module, "record_login_failures", fake.record_login_failures
    )
    monkeypatch.setattr(
        redis_module, "clear_login_failures", fake.clear_login_failures
    )
    return fake


class _FakePipeline:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb) -> bool:
        return False

    def get(self, key: str):
        self.calls.append(("get", key))
        return self

    def ttl(self, key: str):
        self.calls.append(("ttl", key))
        return self

    async def execute(self):
        return ["3", "120"]


class _FakeRedisClient:
    def __init__(self) -> None:
        self.pipeline_obj = _FakePipeline()
        self.eval_calls: list[tuple] = []
        self.deleted: list[str] = []

    def pipeline(self, transaction: bool = True):
        assert transaction is False
        return self.pipeline_obj

    async def eval(self, script: str, numkeys: int, *args):
        self.eval_calls.append((script, numkeys, args))
        return ["1", "900", "2", "900"]

    async def delete(self, *keys: str) -> None:
        self.deleted.extend(keys)


class TestRedisLoginFailureHelpers:
    @pytest.mark.asyncio
    async def test_get_login_failure_reads_count_and_ttl(self, monkeypatch):
        client = _FakeRedisClient()

        async def fake_get_redis():
            return client

        monkeypatch.setattr(redis_module, "get_redis", fake_get_redis)
        assert await redis_module.get_login_failure("login-fail:email:abc") == (
            3,
            120,
        )
        assert client.pipeline_obj.calls == [
            ("get", "login-fail:email:abc"),
            ("ttl", "login-fail:email:abc"),
        ]

    @pytest.mark.asyncio
    async def test_record_and_clear_login_failures_use_atomic_redis_ops(
        self, monkeypatch
    ):
        client = _FakeRedisClient()

        async def fake_get_redis():
            return client

        monkeypatch.setattr(redis_module, "get_redis", fake_get_redis)
        results = await redis_module.record_login_failures(["email", "ip"], 900)
        assert results == [(1, 900), (2, 900)]
        assert client.eval_calls[0][1] == 2
        assert client.eval_calls[0][2] == ("email", "ip", "900")

        await redis_module.clear_login_failures(["email"])
        assert client.deleted == ["email"]


class TestLoginThrottleHelpers:
    def test_keys_hash_normalized_email_and_include_optional_ip(self):
        keys = build_login_throttle_keys("buyer@example.com", "203.0.113.7")
        expected_digest = hashlib.sha256(b"buyer@example.com").hexdigest()

        assert keys.email == f"login-fail:email:{expected_digest}"
        assert keys.ip == "login-fail:ip:203.0.113.7"
        assert "buyer@example.com" not in keys.email

        no_ip = build_login_throttle_keys("buyer@example.com", None)
        assert no_ip.ip is None

    @pytest.mark.asyncio
    async def test_disabled_throttle_skips_redis_calls(self, monkeypatch):
        monkeypatch.setattr(settings, "LOGIN_THROTTLE_ENABLED", False)

        async def fail_if_called(*args, **kwargs):
            raise AssertionError("Redis helper should not be called when disabled")

        monkeypatch.setattr(redis_module, "get_login_failure", fail_if_called)
        monkeypatch.setattr(redis_module, "record_login_failures", fail_if_called)
        monkeypatch.setattr(redis_module, "clear_login_failures", fail_if_called)
        keys = build_login_throttle_keys("a@example.com", "203.0.113.1")

        await enforce_login_throttle(keys)
        await record_login_failure(keys)
        await clear_email_failures(keys)

    @pytest.mark.asyncio
    async def test_limits_raise_429_with_retry_after(self, fake_redis):
        keys = build_login_throttle_keys("buyer@example.com", "203.0.113.7")
        fake_redis.counts[keys.email] = 5

        with pytest.raises(RateLimitException) as exc_info:
            await enforce_login_throttle(keys)

        exc = exc_info.value
        assert exc.status_code == 429
        assert exc.headers == {"Retry-After": "120"}
        assert exc.detail["code"] == "RATE_LIMIT_EXCEEDED"
        assert "Too many failed login attempts" in exc.detail["message"]

    @pytest.mark.asyncio
    async def test_ip_limit_applies_across_email_keys(self, fake_redis):
        keys = build_login_throttle_keys("new@example.com", "203.0.113.7")
        fake_redis.counts[keys.ip] = 20

        with pytest.raises(RateLimitException):
            await enforce_login_throttle(keys)

    @pytest.mark.asyncio
    async def test_below_limit_passes(self, fake_redis):
        keys = build_login_throttle_keys("buyer@example.com", "203.0.113.7")
        fake_redis.counts[keys.email] = 4
        fake_redis.counts[keys.ip] = 19

        await enforce_login_throttle(keys)

    @pytest.mark.asyncio
    async def test_record_and_clear_use_expected_keys(self, fake_redis):
        keys = build_login_throttle_keys("buyer@example.com", "203.0.113.7")

        await record_login_failure(keys)
        assert fake_redis.recorded == [[keys.email, keys.ip]]
        assert fake_redis.counts == {keys.email: 1, keys.ip: 1}

        await clear_email_failures(keys)
        assert fake_redis.cleared == [[keys.email]]
        assert fake_redis.counts == {keys.ip: 1}

    @pytest.mark.asyncio
    async def test_redis_failure_fails_open(self, monkeypatch):
        monkeypatch.setattr(settings, "LOGIN_THROTTLE_ENABLED", True)

        async def broken(*args, **kwargs):
            raise ConnectionError("redis unavailable")

        monkeypatch.setattr(redis_module, "get_login_failure", broken)
        monkeypatch.setattr(redis_module, "record_login_failures", broken)
        monkeypatch.setattr(redis_module, "clear_login_failures", broken)
        keys = build_login_throttle_keys("buyer@example.com", "203.0.113.7")

        await enforce_login_throttle(keys)
        await record_login_failure(keys)
        await clear_email_failures(keys)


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


async def _register(db: AsyncSession, email: str, password: str = "SecurePass1"):
    payload = RegisterRequest(
        email=email,
        username=f"user_{uuid.uuid4().hex[:8]}",
        password=password,
        full_name="Throttle Test",
    )
    return await AuthService(db).register(payload)


class TestAuthServiceThrottle:
    @pytest.mark.asyncio
    async def test_unknown_email_runs_dummy_verification_and_records_generic_failure(
        self, db, fake_redis, monkeypatch
    ):
        calls: list[tuple[str, str]] = []

        def fake_verify(password: str, hashed: str) -> bool:
            calls.append((password, hashed))
            return False

        monkeypatch.setattr(auth_service_module, "verify_password", fake_verify)

        with pytest.raises(UnauthorizedException) as exc_info:
            await AuthService(db).login(
                LoginRequest(email="Missing@Example.com", password="AnyPass1"),
                ip_address="203.0.113.9",
            )

        assert exc_info.value.detail["message"] == "Invalid email or password"
        assert len(calls) == 1
        assert calls[0][0] == "AnyPass1"
        assert calls[0][1]  # dummy hash is always supplied
        keys = build_login_throttle_keys("missing@example.com", "203.0.113.9")
        assert fake_redis.counts == {keys.email: 1, keys.ip: 1}

    @pytest.mark.asyncio
    async def test_wrong_password_records_failure_without_leaking_account_state(
        self, db, fake_redis
    ):
        email = f"wrong_{uuid.uuid4().hex[:8]}@example.com"
        await _register(db, email)

        with pytest.raises(UnauthorizedException) as exc_info:
            await AuthService(db).login(
                LoginRequest(email=email, password="WrongPass1"),
                ip_address="203.0.113.9",
            )

        assert exc_info.value.detail["message"] == "Invalid email or password"
        keys = build_login_throttle_keys(email, "203.0.113.9")
        assert fake_redis.counts[keys.email] == 1

    @pytest.mark.asyncio
    async def test_throttled_login_blocks_before_password_verification(
        self, db, fake_redis, monkeypatch
    ):
        email = f"blocked_{uuid.uuid4().hex[:8]}@example.com"
        await _register(db, email)
        keys = build_login_throttle_keys(email, "203.0.113.9")
        fake_redis.counts[keys.email] = settings.LOGIN_MAX_FAILED_ATTEMPTS

        def fail_if_called(*args, **kwargs):
            raise AssertionError("Password verification must not run when throttled")

        monkeypatch.setattr(auth_service_module, "verify_password", fail_if_called)

        with pytest.raises(RateLimitException) as exc_info:
            await AuthService(db).login(
                LoginRequest(email=email, password="SecurePass1"),
                ip_address="203.0.113.9",
            )

        assert exc_info.value.headers == {"Retry-After": "120"}
        assert fake_redis.counts[keys.email] == settings.LOGIN_MAX_FAILED_ATTEMPTS

    @pytest.mark.asyncio
    async def test_successful_login_clears_email_counter_but_not_ip(
        self, db, fake_redis
    ):
        email = f"clear_{uuid.uuid4().hex[:8]}@example.com"
        await _register(db, email)
        keys = build_login_throttle_keys(email, "203.0.113.9")
        fake_redis.counts[keys.email] = 2
        fake_redis.counts[keys.ip] = 2

        tokens = await AuthService(db).login(
            LoginRequest(email=email, password="SecurePass1"),
            ip_address="203.0.113.9",
        )

        assert tokens.access_token
        assert keys.email not in fake_redis.counts
        assert fake_redis.counts[keys.ip] == 2
        assert fake_redis.cleared == [[keys.email]]

    @pytest.mark.asyncio
    async def test_redis_outage_fails_open_for_valid_and_invalid_credentials(
        self, db, monkeypatch
    ):
        monkeypatch.setattr(settings, "LOGIN_THROTTLE_ENABLED", True)

        async def broken(*args, **kwargs):
            raise ConnectionError("redis unavailable")

        monkeypatch.setattr(redis_module, "get_login_failure", broken)
        monkeypatch.setattr(redis_module, "record_login_failures", broken)
        monkeypatch.setattr(redis_module, "clear_login_failures", broken)

        email = f"outage_{uuid.uuid4().hex[:8]}@example.com"
        await _register(db, email)
        service = AuthService(db)

        with pytest.raises(UnauthorizedException):
            await service.login(
                LoginRequest(email=email, password="WrongPass1"),
                ip_address="203.0.113.9",
            )
        tokens = await service.login(
            LoginRequest(email=email, password="SecurePass1"),
            ip_address="203.0.113.9",
        )
        assert tokens.access_token

    @pytest.mark.asyncio
    async def test_inactive_account_with_correct_password_still_denied(self, db, fake_redis):
        email = f"inactive_{uuid.uuid4().hex[:8]}@example.com"
        user = await _register(db, email)
        user.is_active = False
        db.add(user)
        await db.flush()

        with pytest.raises(UnauthorizedException) as exc_info:
            await AuthService(db).login(
                LoginRequest(email=email, password="SecurePass1"),
                ip_address="203.0.113.9",
            )
        assert exc_info.value.detail["message"] == "Account is disabled"
        assert await db.get(User, user.id) is not None
