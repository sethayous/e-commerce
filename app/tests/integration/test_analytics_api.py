"""Integration tests for behavior analytics ingestion hardening."""

from __future__ import annotations

import uuid
from decimal import Decimal

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config.settings import settings
from app.core.database import redis as redis_module
from app.core.database.session import Base, get_db
from app.main import create_app
from app.models import BehaviorEvent, UserRole
from app.tests.factories import seed_user, seed_variant

TEST_DB_URL = "sqlite+aiosqlite:///:memory:"
pytestmark = pytest.mark.integration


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
async def client(db: AsyncSession) -> AsyncClient:
    app = create_app()

    async def _override_db():
        yield db

    app.dependency_overrides[get_db] = _override_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac


async def _login(client: AsyncClient, email: str) -> dict[str, str]:
    response = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Pass1234"},
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


class TestAnalyticsApiIngestion:
    @pytest.mark.asyncio
    async def test_anonymous_event_is_recorded_with_bounded_fields(
        self, client: AsyncClient, db: AsyncSession
    ):
        session_id = f"sess-{uuid.uuid4().hex}"
        response = await client.post(
            "/api/v1/analytics/events",
            json={
                "event_type": "view",
                "session_id": session_id,
                "event_data": {"source": "home"},
            },
        )
        assert response.status_code == 202, response.text
        assert response.json() == {"tracked": True}

        event = (
            await db.execute(
                select(BehaviorEvent).where(
                    BehaviorEvent.session_id == session_id
                )
            )
        ).scalar_one()
        assert event.event_type.value == "view"
        assert event.user_id is None
        assert event.event_data == {"source": "home"}

    @pytest.mark.asyncio
    async def test_client_purchase_and_bad_payloads_are_rejected(
        self, client: AsyncClient, db: AsyncSession
    ):
        purchase = await client.post(
            "/api/v1/analytics/events",
            json={"event_type": "purchase", "product_id": str(uuid.uuid4())},
        )
        assert purchase.status_code == 422, purchase.text

        extra = await client.post(
            "/api/v1/analytics/events",
            json={"event_type": "view", "user_id": str(uuid.uuid4())},
        )
        assert extra.status_code == 422, extra.text

        oversized = await client.post(
            "/api/v1/analytics/events",
            json={
                "event_type": "view",
                "event_data": {f"k{i}": "x" * 400 for i in range(10)},
            },
        )
        assert oversized.status_code == 422, oversized.text

        bad_session = await client.post(
            "/api/v1/analytics/events",
            json={"event_type": "view", "session_id": "a/b"},
        )
        assert bad_session.status_code == 422, bad_session.text

    @pytest.mark.asyncio
    async def test_authenticated_event_uses_authenticated_user(
        self, client: AsyncClient, db: AsyncSession
    ):
        user = await seed_user(db)
        headers = await _login(client, user.email)
        session_id = f"sess-{uuid.uuid4().hex}"

        response = await client.post(
            "/api/v1/analytics/events/me",
            headers=headers,
            json={"event_type": "wishlist", "session_id": session_id},
        )
        assert response.status_code == 202, response.text

        event = (
            await db.execute(
                select(BehaviorEvent).where(
                    BehaviorEvent.session_id == session_id
                )
            )
        ).scalar_one()
        assert event.user_id == user.id

    @pytest.mark.asyncio
    async def test_analytics_ingestion_rate_limits_ip_and_session(
        self, client: AsyncClient, monkeypatch
    ):
        calls: list[tuple[str, int, int]] = []

        async def fake_check(key: str, max_requests: int, window_seconds: int):
            calls.append((key, max_requests, window_seconds))
            return (not key.startswith("analytics:session:"), 0)

        monkeypatch.setattr(settings, "ENABLE_RATE_LIMITING", True)
        monkeypatch.setattr(redis_module, "check_rate_limit", fake_check)

        session_id = f"sess-{uuid.uuid4().hex}"
        response = await client.post(
            "/api/v1/analytics/events",
            json={"event_type": "view", "session_id": session_id},
        )
        assert response.status_code == 429, response.text
        assert response.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"
        assert any(key.startswith("analytics:ip:") for key, *_ in calls)
        assert any(key == f"analytics:session:{session_id}" for key, *_ in calls)

    @pytest.mark.asyncio
    async def test_authenticated_ingestion_checks_user_ip_and_session_limits(
        self, client: AsyncClient, db: AsyncSession, monkeypatch
    ):
        user = await seed_user(db)
        headers = await _login(client, user.email)
        calls: list[tuple[str, int, int]] = []

        async def allow_check(key: str, max_requests: int, window_seconds: int):
            calls.append((key, max_requests, window_seconds))
            return (True, 0)

        monkeypatch.setattr(settings, "ENABLE_RATE_LIMITING", True)
        monkeypatch.setattr(redis_module, "check_rate_limit", allow_check)

        session_id = f"sess-{uuid.uuid4().hex}"
        response = await client.post(
            "/api/v1/analytics/events/me",
            headers=headers,
            json={"event_type": "view", "session_id": session_id},
        )
        assert response.status_code == 202, response.text
        keys = [key for key, *_ in calls]
        assert f"analytics:user:{user.id}" in keys
        assert any(key.startswith("analytics:ip:") for key in keys)
        assert f"analytics:session:{session_id}" in keys

        async def block_user(key: str, max_requests: int, window_seconds: int):
            calls.append((key, max_requests, window_seconds))
            return (not key.startswith("analytics:user:"), 0)

        monkeypatch.setattr(redis_module, "check_rate_limit", block_user)
        blocked = await client.post(
            "/api/v1/analytics/events/me",
            headers=headers,
            json={"event_type": "view", "session_id": session_id},
        )
        assert blocked.status_code == 429, blocked.text
        assert blocked.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"

    @pytest.mark.asyncio
    async def test_product_id_is_validated_before_recording(
        self, client: AsyncClient, db: AsyncSession
    ):
        unknown = await client.post(
            "/api/v1/analytics/events",
            json={"event_type": "view", "product_id": str(uuid.uuid4())},
        )
        assert unknown.status_code == 422, unknown.text

        vendor = await seed_user(db, role=UserRole.VENDOR)
        variant = await seed_variant(
            db, vendor.id, price=Decimal("19.99"), stock=5
        )
        session_id = f"sess-{uuid.uuid4().hex}"
        recorded = await client.post(
            "/api/v1/analytics/events",
            json={
                "event_type": "view",
                "session_id": session_id,
                "product_id": str(variant.product_id),
            },
        )
        assert recorded.status_code == 202, recorded.text
        event = (
            await db.execute(
                select(BehaviorEvent).where(
                    BehaviorEvent.session_id == session_id
                )
            )
        ).scalar_one()
        assert event.product_id == variant.product_id

    @pytest.mark.asyncio
    async def test_admin_report_endpoints_require_admin(self, client: AsyncClient):
        for path in (
            "/api/v1/analytics/revenue",
            "/api/v1/analytics/top-products",
            "/api/v1/analytics/funnel",
            "/api/v1/analytics/customers",
        ):
            response = await client.get(path)
            assert response.status_code == 401, (path, response.text)
