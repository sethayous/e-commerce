"""Database extraction, offline training, artifact persistence, and publication."""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from redis.asyncio import Redis
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config.settings import settings
from app.ml.artifacts import save_bundle
from app.ml.recommenders.trainer import train_recommendation_bundle
from app.ml.types import InteractionRecord, ProductRecord
from app.models.analytics.behavior_event import BehaviorEvent
from app.models.catalog.product import Product
from app.models.enums.analytics import EventType

logger = logging.getLogger(__name__)
_ACTIVE_VERSION_KEY = "ml:recommendations:active_version"
_KEY_PREFIX = "ml:recommendations"


async def extract_training_data(
    db: AsyncSession,
) -> tuple[list[InteractionRecord], list[ProductRecord]]:
    """Load bounded, active-catalog training data using scalar records."""
    product_result = await db.execute(
        select(
            Product.id,
            Product.category_id,
            Product.name,
            Product.attributes,
            Product.is_featured,
            Product.average_rating,
        )
        .where(Product.is_active.is_(True))
        .order_by(Product.id)
    )
    products = [
        ProductRecord(
            product_id=str(row.id),
            category_id=str(row.category_id),
            name=row.name,
            attributes=dict(row.attributes or {}),
            is_featured=bool(row.is_featured),
            average_rating=float(row.average_rating or 0.0),
        )
        for row in product_result.all()
    ]
    if not products:
        return [], []

    since = datetime.now(UTC) - timedelta(days=settings.ML_TRAINING_WINDOW_DAYS)
    event_day = func.date_trunc("day", BehaviorEvent.created_at).label("event_day")
    event_count = func.count(BehaviorEvent.id).label("event_count")
    supported_events = [
        EventType.VIEW,
        EventType.CLICK,
        EventType.WISHLIST,
        EventType.ADD_TO_CART,
        EventType.PURCHASE,
    ]
    event_result = await db.execute(
        select(
            BehaviorEvent.user_id,
            BehaviorEvent.product_id,
            BehaviorEvent.event_type,
            event_day,
            event_count,
        )
        .join(Product, Product.id == BehaviorEvent.product_id)
        .where(
            BehaviorEvent.user_id.is_not(None),
            BehaviorEvent.product_id.is_not(None),
            BehaviorEvent.created_at >= since,
            BehaviorEvent.event_type.in_(supported_events),
            Product.is_active.is_(True),
        )
        .group_by(
            BehaviorEvent.user_id,
            BehaviorEvent.product_id,
            BehaviorEvent.event_type,
            event_day,
        )
        .order_by(event_day.asc())
    )
    interactions: list[InteractionRecord] = []
    for row in event_result.all():
        interactions.append(
            InteractionRecord(
                user_id=str(row.user_id),
                product_id=str(row.product_id),
                event_type=str(row.event_type),
                created_at=row.event_day,
                count=int(row.event_count),
            )
        )
    return interactions, products


async def publish_bundle(bundle: dict[str, Any], redis: Redis | None) -> None:
    """Publish an immutable version, switching the active pointer last."""
    if redis is None:
        return
    version = str(bundle["version"])
    base = f"{_KEY_PREFIX}:{version}"
    ttl = settings.ML_CACHE_TTL_SECONDS
    pipe = redis.pipeline(transaction=False)
    pipe.set(f"{base}:popular", json.dumps(bundle.get("popular", [])), ex=ttl)
    pipe.set(
        f"{base}:metadata",
        json.dumps(
            {
                "version": version,
                "generated_at": bundle.get("generated_at"),
                "metrics": bundle.get("metrics", {}),
            }
        ),
        ex=ttl,
    )
    operation_count = 2
    for user_id, ranking in bundle.get("users", {}).items():
        pipe.set(f"{base}:user:{user_id}", json.dumps(ranking), ex=ttl)
        operation_count += 1
        if operation_count >= 500:
            await pipe.execute()
            pipe = redis.pipeline(transaction=False)
            operation_count = 0
    for product_id, ranking in bundle.get("products", {}).items():
        pipe.set(f"{base}:product:{product_id}", json.dumps(ranking), ex=ttl)
        operation_count += 1
        if operation_count >= 500:
            await pipe.execute()
            pipe = redis.pipeline(transaction=False)
            operation_count = 0
    if operation_count:
        await pipe.execute()
    await redis.set(_ACTIVE_VERSION_KEY, version, ex=ttl)


async def train_and_publish(
    db: AsyncSession,
    redis: Redis | None = None,
) -> dict[str, Any]:
    """Train the hybrid recommender and atomically publish its serving bundle."""
    interactions, products = await extract_training_data(db)
    if not products:
        return {
            "status": "skipped",
            "reason": "no_active_products",
            "events": len(interactions),
            "products": 0,
        }

    bundle = await asyncio.to_thread(
        train_recommendation_bundle,
        interactions,
        products,
        half_life_days=settings.ML_EVENT_HALF_LIFE_DAYS,
        min_interactions=settings.MIN_INTERACTIONS_FOR_CF,
        neighbors_per_item=settings.ML_NEIGHBORS_PER_ITEM,
        max_recommendations=settings.ML_MAX_RECOMMENDATIONS,
    )
    await asyncio.to_thread(save_bundle, bundle, settings.ML_ARTIFACT_PATH)
    try:
        await publish_bundle(bundle, redis)
    except Exception as exc:
        # The shared artifact still provides a valid serving path.
        logger.exception("ML artifact saved, but Redis publication failed: %s", exc)
    return {
        "status": "trained",
        "version": bundle["version"],
        "generated_at": bundle["generated_at"],
        "metrics": bundle["metrics"],
        "artifact": str(settings.ML_ARTIFACT_PATH),
    }
