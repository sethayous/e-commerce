from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest

from app.ml.artifacts import load_bundle, save_bundle
from app.ml.recommenders.engine import RecommendationEngine
from app.ml.recommenders.trainer import train_recommendation_bundle
from app.ml.training import publish_bundle
from app.ml.types import InteractionRecord, ProductRecord


class FakeScalarResult:
    def __init__(self, values):
        self.values = values

    def scalars(self):
        return self

    def all(self):
        return list(self.values)


class FakeDB:
    def __init__(self, active_ids):
        self.active_ids = active_ids
        self.execute_calls = 0

    async def execute(self, statement):
        del statement
        self.execute_calls += 1
        return FakeScalarResult(self.active_ids)


class FakePipeline:
    def __init__(self, redis: "FakeRedis") -> None:
        self.redis = redis
        self.operations: list[tuple[str, str]] = []

    def set(self, key: str, value: str, **kwargs):
        del kwargs
        self.operations.append((key, value))
        return self

    async def execute(self):
        for key, value in self.operations:
            self.redis.values[key] = value
        count = len(self.operations)
        self.operations.clear()
        return [True] * count


class FakeRedis:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}

    async def get(self, key: str):
        return self.values.get(key)

    async def set(self, key: str, value: str, **kwargs):
        del kwargs
        self.values[key] = value
        return True

    def pipeline(self, transaction: bool = False):
        del transaction
        return FakePipeline(self)


def _records():
    users = [str(uuid4()), str(uuid4())]
    products = [str(uuid4()), str(uuid4()), str(uuid4())]
    catalog = [
        ProductRecord(
            products[0], "input", "Wireless Mouse", {"color": "black"}, True, 4.6
        ),
        ProductRecord(
            products[1], "input", "Gaming Mouse", {"color": "red"}, False, 4.2
        ),
        ProductRecord(
            products[2],
            "keyboard",
            "Mechanical Keyboard",
            {"switch": "blue"},
            False,
            4.8,
        ),
    ]
    now = datetime.now(UTC)
    interactions = [
        InteractionRecord(users[0], products[0], "view", now - timedelta(days=2)),
        InteractionRecord(users[0], products[1], "purchase", now - timedelta(days=1)),
        InteractionRecord(users[1], products[0], "purchase", now - timedelta(days=1)),
        InteractionRecord(users[1], products[2], "add_to_cart", now),
    ]
    return users, products, catalog, interactions


def test_training_creates_rankings_and_atomic_artifact(tmp_path: Path):
    _, products, catalog, interactions = _records()
    bundle = train_recommendation_bundle(
        interactions,
        catalog,
        half_life_days=45,
        min_interactions=1,
        neighbors_per_item=2,
        max_recommendations=10,
    )
    assert bundle["metrics"]["events"] == 4
    assert "precision_at_10" in bundle["metrics"]
    assert "recall_at_10" in bundle["metrics"]
    assert bundle["popular"]
    assert set(bundle["products"]) == set(products)

    path = tmp_path / "recommendation_bundle.json.gz"
    save_bundle(bundle, path)
    assert load_bundle(path) == bundle
    assert not path.with_suffix(path.suffix + ".tmp").exists()


@pytest.mark.asyncio
async def test_published_rankings_are_served_and_filtered_by_active_catalog(
    tmp_path: Path,
):
    users, products, catalog, interactions = _records()
    bundle = train_recommendation_bundle(
        interactions,
        catalog,
        half_life_days=45,
        min_interactions=1,
        neighbors_per_item=2,
        max_recommendations=10,
    )
    redis = FakeRedis()
    await publish_bundle(bundle, redis)  # type: ignore[arg-type]

    db = FakeDB({UUID(product_id) for product_id in products})
    engine = RecommendationEngine(
        db,  # type: ignore[arg-type]
        redis,  # type: ignore[arg-type]
        artifact_path=tmp_path / "missing.gz",
    )
    personalized = await engine.recommend(UUID(users[0]), limit=5)
    similar = await engine.similar_products(UUID(products[0]), limit=5)
    status = await engine.status()

    assert personalized
    assert similar
    assert status["ready"] is True
    assert status["source"] == "redis"
    assert db.execute_calls == 2
