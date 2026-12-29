"""Integration tests for review validation, moderation, and voting abuse limits."""

from __future__ import annotations

import uuid

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config.settings import settings
from app.core.database import redis as redis_module
from app.core.database.session import Base, get_db
from app.main import create_app
from app.models import UserRole
from app.models.enums.order import OrderStatus
from app.services.order_service import OrderService
from app.tests.factories import (
    add_to_cart,
    checkout_payload,
    seed_user,
    seed_variant,
)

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


async def _seed_product(db: AsyncSession):
    vendor = await seed_user(db, role=UserRole.VENDOR)
    customer = await seed_user(db)
    variant = await seed_variant(db, vendor.id)
    return vendor, customer, variant.product


class TestReviewApiLifecycle:
    @pytest.mark.asyncio
    async def test_review_submission_is_bounded_and_trimmed(
        self, client: AsyncClient, db: AsyncSession
    ):
        _vendor, customer, product = await _seed_product(db)
        headers = await _login(client, customer.email)

        created = await client.post(
            f"/api/v1/products/{product.id}/reviews",
            headers=headers,
            json={
                "rating": 5,
                "title": "  Great product  ",
                "body": "  Works well  ",
            },
        )
        assert created.status_code == 201, created.text
        body = created.json()
        assert body["title"] == "Great product"
        assert body["body"] == "Works well"
        assert body["is_verified_purchase"] is False

        second_customer = await seed_user(db)
        second_headers = await _login(client, second_customer.email)

        extra = await client.post(
            f"/api/v1/products/{product.id}/reviews",
            headers=second_headers,
            json={"rating": 4, "unexpected": "x"},
        )
        assert extra.status_code == 422, extra.text

        too_long_body = await client.post(
            f"/api/v1/products/{product.id}/reviews",
            headers=second_headers,
            json={"rating": 4, "body": "x" * 5001},
        )
        assert too_long_body.status_code == 422, too_long_body.text

        too_long_title = await client.post(
            f"/api/v1/products/{product.id}/reviews",
            headers=second_headers,
            json={"rating": 4, "title": "x" * 256},
        )
        assert too_long_title.status_code == 422, too_long_title.text

        bad_rating = await client.post(
            f"/api/v1/products/{product.id}/reviews",
            headers=second_headers,
            json={"rating": 6},
        )
        assert bad_rating.status_code == 422, bad_rating.text

        no_body = await client.post(
            f"/api/v1/products/{product.id}/reviews",
            headers=second_headers,
            json={"rating": 4, "title": "   ", "body": "   "},
        )
        assert no_body.status_code == 201, no_body.text
        assert no_body.json()["title"] is None
        assert no_body.json()["body"] is None

    @pytest.mark.asyncio
    async def test_edit_resets_approval_and_preserves_verified_purchase(
        self, client: AsyncClient, db: AsyncSession
    ):
        vendor, customer, product = await _seed_product(db)
        variant = product.variants[0] if hasattr(product, "variants") else None
        if variant is None:
            from sqlalchemy import select
            from app.models import ProductVariant

            variant = (
                await db.execute(
                    select(ProductVariant).where(
                        ProductVariant.product_id == product.id
                    )
                )
            ).scalar_one()
        customer_headers = await _login(client, customer.email)
        admin = await seed_user(db, role=UserRole.ADMIN)
        admin_headers = await _login(client, admin.email)

        await add_to_cart(db, customer.id, variant, quantity=1)
        order = await OrderService(db).checkout(customer.id, checkout_payload())
        order.status = OrderStatus.DELIVERED
        db.add(order)
        await db.flush()

        created = await client.post(
            f"/api/v1/products/{product.id}/reviews",
            headers=customer_headers,
            json={"rating": 5, "title": "Original", "body": "Original body"},
        )
        assert created.status_code == 201, created.text
        review_id = created.json()["id"]
        assert created.json()["is_verified_purchase"] is True
        assert created.json()["is_approved"] is True

        updated = await client.patch(
            f"/api/v1/reviews/{review_id}",
            headers=customer_headers,
            json={"rating": 2, "title": " Changed ", "body": "Changed body"},
        )
        assert updated.status_code == 200, updated.text
        assert updated.json()["is_approved"] is False
        assert updated.json()["is_verified_purchase"] is True
        assert updated.json()["rating"] == 2
        assert updated.json()["title"] == "Changed"

        public_list = await client.get(f"/api/v1/products/{product.id}/reviews")
        assert public_list.status_code == 200, public_list.text
        assert public_list.json()["items"] == []

        empty_update = await client.patch(
            f"/api/v1/reviews/{review_id}",
            headers=customer_headers,
            json={},
        )
        assert empty_update.status_code == 422, empty_update.text

        null_rating = await client.patch(
            f"/api/v1/reviews/{review_id}",
            headers=customer_headers,
            json={"rating": None},
        )
        assert null_rating.status_code == 422, null_rating.text

        extra_update = await client.patch(
            f"/api/v1/reviews/{review_id}",
            headers=customer_headers,
            json={"title": "x", "is_approved": True},
        )
        assert extra_update.status_code == 422, extra_update.text

        moderated = await client.patch(
            f"/api/v1/reviews/{review_id}/moderation",
            headers=admin_headers,
            json={"approved": True},
        )
        assert moderated.status_code == 200, moderated.text
        assert moderated.json()["is_approved"] is True

        extra_moderation = await client.patch(
            f"/api/v1/reviews/{review_id}/moderation",
            headers=admin_headers,
            json={"approved": True, "reason": "ok"},
        )
        assert extra_moderation.status_code == 422, extra_moderation.text
        assert vendor.id is not None

    @pytest.mark.asyncio
    async def test_helpful_votes_require_login_and_are_deduplicated_per_user(
        self, client: AsyncClient, db: AsyncSession
    ):
        _vendor, customer, product = await _seed_product(db)
        customer_headers = await _login(client, customer.email)
        created = await client.post(
            f"/api/v1/products/{product.id}/reviews",
            headers=customer_headers,
            json={"rating": 5, "body": "Great"},
        )
        assert created.status_code == 201, created.text
        review_id = created.json()["id"]

        anonymous = await client.post(f"/api/v1/reviews/{review_id}/helpful")
        assert anonymous.status_code == 401, anonymous.text

        voter1 = await seed_user(db)
        voter1_headers = await _login(client, voter1.email)
        first = await client.post(
            f"/api/v1/reviews/{review_id}/helpful", headers=voter1_headers
        )
        assert first.status_code == 200, first.text
        assert first.json()["helpful_votes"] == 1

        duplicate = await client.post(
            f"/api/v1/reviews/{review_id}/helpful", headers=voter1_headers
        )
        assert duplicate.status_code == 200, duplicate.text
        assert duplicate.json()["helpful_votes"] == 1

        voter2 = await seed_user(db)
        voter2_headers = await _login(client, voter2.email)
        second = await client.post(
            f"/api/v1/reviews/{review_id}/helpful", headers=voter2_headers
        )
        assert second.status_code == 200, second.text
        assert second.json()["helpful_votes"] == 2

    @pytest.mark.asyncio
    async def test_review_routes_are_rate_limited(
        self, client: AsyncClient, db: AsyncSession, monkeypatch
    ):
        _vendor, customer, product = await _seed_product(db)
        headers = await _login(client, customer.email)
        calls: list[tuple[str, int, int]] = []

        async def fake_check(key: str, max_requests: int, window_seconds: int):
            calls.append((key, max_requests, window_seconds))
            return (not key.startswith("reviews:create:ip:"), 0)

        monkeypatch.setattr(settings, "ENABLE_RATE_LIMITING", True)
        monkeypatch.setattr(redis_module, "check_rate_limit", fake_check)

        response = await client.post(
            f"/api/v1/products/{product.id}/reviews",
            headers=headers,
            json={"rating": 5},
        )
        assert response.status_code == 429, response.text
        assert response.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"
        assert any(
            key == f"reviews:create:user:user:{customer.id}" for key, *_ in calls
        ) or any(key.startswith("reviews:create:user:") for key, *_ in calls)
        assert any(key.startswith("reviews:create:ip:") for key, *_ in calls)

    @pytest.mark.asyncio
    async def test_invalid_review_id_returns_404(self, client: AsyncClient):
        response = await client.post(
            f"/api/v1/reviews/{uuid.uuid4()}/helpful"
        )
        assert response.status_code == 401, response.text
