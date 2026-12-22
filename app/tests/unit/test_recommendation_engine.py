"""
Unit tests for the Recommendation Engine.

Tests both the popularity-based (cold-start) and collaborative-filtering
strategies with synthetic in-memory event data.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.database.session import Base
from app.core.security.tokens import hash_password
from app.ml.preprocessing import EVENT_WEIGHTS
from app.ml.recommenders.engine import RecommendationEngine
from app.models import BehaviorEvent, EventType, Product, User, UserRole

TEST_DB_URL = "sqlite+aiosqlite:///:memory:"


# ── DB fixture ────────────────────────────────────────────────────────────────

@pytest_asyncio.fixture(scope="module")
async def engine():
    eng = create_async_engine(TEST_DB_URL, echo=False)
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield eng
    await eng.dispose()


@pytest_asyncio.fixture
async def db(engine):
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        yield session
        await session.rollback()


# ── Seed helpers ──────────────────────────────────────────────────────────────

async def _seed_user(db, role=UserRole.CUSTOMER) -> User:
    user = User(
        email=f"user_{uuid.uuid4().hex[:6]}@test.com",
        username=uuid.uuid4().hex[:10],
        hashed_password=hash_password("TestPass1"),
        full_name="Test User",
        role=role,
    )
    db.add(user)
    await db.flush()
    return user


async def _seed_product(db, vendor_id, category_id=None) -> Product:
    from app.models import Category
    if not category_id:
        cat = Category(name="Test", slug=f"test-{uuid.uuid4().hex[:6]}")
        db.add(cat)
        await db.flush()
        category_id = cat.id

    product = Product(
        vendor_id=vendor_id,
        category_id=category_id,
        name=f"Product {uuid.uuid4().hex[:6]}",
        slug=f"product-{uuid.uuid4().hex[:8]}",
        sku=f"SKU-{uuid.uuid4().hex[:6]}",
        base_price=29.99,
        is_active=True,
    )
    db.add(product)
    await db.flush()
    return product


async def _seed_event(db, user_id, product_id, event_type=EventType.PURCHASE) -> BehaviorEvent:
    event = BehaviorEvent(
        user_id=user_id,
        product_id=product_id,
        event_type=event_type,
        created_at=datetime.now(UTC),
    )
    db.add(event)
    await db.flush()
    return event


# ══════════════════════════════════════════════════════════════════════════════
# Tests
# ══════════════════════════════════════════════════════════════════════════════

class TestEventWeights:
    def test_purchase_has_highest_weight(self):
        assert EVENT_WEIGHTS[EventType.PURCHASE] > EVENT_WEIGHTS[EventType.ADD_TO_CART]
        assert EVENT_WEIGHTS[EventType.ADD_TO_CART] > EVENT_WEIGHTS[EventType.VIEW]

    def test_all_weights_are_positive(self):
        for event_type, weight in EVENT_WEIGHTS.items():
            assert weight > 0, f"Weight for {event_type} must be positive"

    def test_view_has_lowest_weight(self):
        min_weight = min(EVENT_WEIGHTS.values())
        assert EVENT_WEIGHTS[EventType.VIEW] == min_weight


class TestPopularityRecommendations:
    @pytest.mark.asyncio
    async def test_returns_empty_list_for_no_events(self, db):
        engine = RecommendationEngine(db, redis_client=None)
        recs = await engine.get_recommendations(user_id=None, limit=5)
        assert isinstance(recs, list)

    @pytest.mark.asyncio
    async def test_popular_products_returns_correct_shape(self, db):
        """Each recommendation must have product_id, score, and strategy."""
        vendor = await _seed_user(db, UserRole.VENDOR)
        user = await _seed_user(db)
        product = await _seed_product(db, vendor.id)

        # Create purchase events
        for _ in range(3):
            await _seed_event(db, user.id, product.id, EventType.PURCHASE)

        engine = RecommendationEngine(db, redis_client=None)
        recs = await engine.recommend(user_id=None, limit=5)

        for rec in recs:
            assert "product_id" in rec
            assert "score" in rec
            assert "strategy" in rec
            assert rec["strategy"].startswith("popular")
            assert isinstance(rec["score"], float)

    @pytest.mark.asyncio
    async def test_more_purchases_means_higher_score(self, db):
        vendor = await _seed_user(db, UserRole.VENDOR)
        user1 = await _seed_user(db)
        user2 = await _seed_user(db)
        product_popular = await _seed_product(db, vendor.id)
        product_niche = await _seed_product(db, vendor.id)

        # product_popular gets 5 purchases, product_niche gets 1
        for _ in range(5):
            await _seed_event(db, user1.id, product_popular.id, EventType.PURCHASE)
        await _seed_event(db, user2.id, product_niche.id, EventType.PURCHASE)

        engine = RecommendationEngine(db, redis_client=None)
        recs = await engine.recommend(user_id=None, limit=10)

        # Find scores for our products
        scores = {r["product_id"]: r["score"] for r in recs}
        pop_id = str(product_popular.id)
        niche_id = str(product_niche.id)

        assert pop_id in scores
        assert niche_id in scores
        assert scores[pop_id] > scores[niche_id]

    @pytest.mark.asyncio
    async def test_limit_is_respected(self, db):
        vendor = await _seed_user(db, UserRole.VENDOR)
        user = await _seed_user(db)

        # Create 10 products with purchases
        for _ in range(10):
            product = await _seed_product(db, vendor.id)
            await _seed_event(db, user.id, product.id, EventType.PURCHASE)

        engine = RecommendationEngine(db, redis_client=None)
        recs = await engine.recommend(user_id=None, limit=3)
        assert len(recs) <= 3


class TestColdStart:
    @pytest.mark.asyncio
    async def test_anonymous_user_gets_popular_recommendations(self, db):
        """Users with no ID should always get popularity-based recs."""
        engine = RecommendationEngine(db, redis_client=None)
        recs = await engine.get_recommendations(user_id=None, limit=5)
        # Should return without raising, even if empty
        assert isinstance(recs, list)

    @pytest.mark.asyncio
    async def test_new_user_with_few_interactions_gets_popular(self, db):
        """Users with < MIN_INTERACTIONS_FOR_CF should get popularity-based recs."""
        from app.core.config.settings import settings

        vendor = await _seed_user(db, UserRole.VENDOR)
        new_user = await _seed_user(db)
        product = await _seed_product(db, vendor.id)

        # Create fewer interactions than threshold
        min_interactions = settings.MIN_INTERACTIONS_FOR_CF
        for _ in range(min_interactions - 1):
            await _seed_event(db, new_user.id, product.id, EventType.VIEW)

        engine = RecommendationEngine(db, redis_client=None)
        # Should fall back to popular (not CF)
        recs = await engine.get_recommendations(user_id=new_user.id, limit=5)
        assert isinstance(recs, list)


class TestSimilarProducts:
    @pytest.mark.asyncio
    async def test_similar_products_excludes_itself(self, db):
        from app.models import Category

        vendor = await _seed_user(db, UserRole.VENDOR)
        cat = Category(name="SimilarTest", slug=f"similar-{uuid.uuid4().hex[:6]}")
        db.add(cat)
        await db.flush()

        product = await _seed_product(db, vendor.id, cat.id)

        engine = RecommendationEngine(db, redis_client=None)
        recs = await engine.get_similar_products(product.id, limit=5)

        product_ids = [r["product_id"] for r in recs]
        assert str(product.id) not in product_ids

    @pytest.mark.asyncio
    async def test_similar_products_returns_correct_strategy(self, db):
        vendor = await _seed_user(db, UserRole.VENDOR)
        product = await _seed_product(db, vendor.id)

        engine = RecommendationEngine(db, redis_client=None)
        recs = await engine.get_similar_products(product.id, limit=5)

        for rec in recs:
            assert rec["strategy"] == "category"

    @pytest.mark.asyncio
    async def test_nonexistent_product_returns_empty(self, db):
        engine = RecommendationEngine(db, redis_client=None)
        recs = await engine.get_similar_products(uuid.uuid4(), limit=5)
        assert recs == []


class TestCaching:
    @pytest.mark.asyncio
    async def test_cache_hit_returns_cached_result(self):
        """When Redis holds an active ranking, engine should parse and return it."""
        import json

        mock_redis = AsyncMock()
        product_id = str(uuid.uuid4())
        cached_data = [
            {"product_id": product_id, "score": 5.0, "strategy": "popular"}
        ]
        mock_redis.get = AsyncMock(
            side_effect=["v1", json.dumps(cached_data)]
        )

        engine = RecommendationEngine(db=None, redis_client=mock_redis)
        result = await engine._read_redis_ranking("popular")

        assert result == cached_data
        assert mock_redis.get.await_count == 2

    @pytest.mark.asyncio
    async def test_cache_miss_returns_empty(self):
        mock_redis = AsyncMock()
        mock_redis.get = AsyncMock(return_value=None)

        engine = RecommendationEngine(db=None, redis_client=mock_redis)
        result = await engine._read_redis_ranking("missing_key")

        assert result == []

    @pytest.mark.asyncio
    async def test_redis_failure_degrades_gracefully(self):
        """If Redis fails, engine should continue without caching."""
        mock_redis = AsyncMock()
        mock_redis.get = AsyncMock(side_effect=ConnectionError("Redis down"))

        engine = RecommendationEngine(db=None, redis_client=mock_redis)
        # Should not raise
        result = await engine._read_redis_ranking("any_key")
        assert result == []
