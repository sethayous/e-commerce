"""
Recommendation Engine.

Implements a two-tier recommendation strategy:

  Tier 1 – Popularity-based (cold start / anonymous users):
    Returns top-N products by purchase frequency in the last 30 days.

  Tier 2 – Collaborative Filtering (warm users with ≥ MIN_INTERACTIONS events):
    Uses a user-item interaction matrix with implicit feedback.
    Cosine similarity between user vectors to find nearest neighbors.
    Recommends products liked by similar users but not yet seen by this user.

  Category-based:
    Used for "more like this" sections on product detail pages.

In production the model is trained offline via a Celery periodic task
and cached in Redis. This module serves the cached recommendations.

Future: Swap the sklearn CF for a PyTorch-based model or a dedicated
recommendation service (e.g. Amazon Personalize, Google Recommendations AI).
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta
from uuid import UUID

import numpy as np
import pandas as pd
from sklearn.metrics.pairwise import cosine_similarity
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config.settings import settings
from app.models.analytics.behavior_event import BehaviorEvent
from app.models.catalog.product import Product
from app.models.enums.analytics import EventType

logger = logging.getLogger(__name__)

# Weight of each event type for implicit feedback scoring
EVENT_WEIGHTS: dict[str, float] = {
    EventType.VIEW: 1.0,
    EventType.ADD_TO_CART: 3.0,
    EventType.WISHLIST: 2.0,
    EventType.PURCHASE: 5.0,
}


class RecommendationEngine:
    """
    Stateless recommendation engine.
    Weights and interaction data are loaded fresh on each call (with Redis caching).
    """

    def __init__(self, db: AsyncSession, redis_client=None) -> None:
        self._db = db
        self._redis = redis_client

    # ── Public API ────────────────────────────────────────────────────────────
    async def get_recommendations(
        self,
        user_id: UUID | None = None,
        limit: int = settings.RECOMMENDATION_BATCH_SIZE,
    ) -> list[dict]:
        """
        Entry point. Selects the appropriate strategy based on user history.
        Returns a list of {product_id, score, strategy} dicts.
        """
        if user_id is None:
            return await self._popular_products(limit)

        interaction_count = await self._count_user_interactions(user_id)
        if interaction_count < settings.MIN_INTERACTIONS_FOR_CF:
            # Cold start – fall back to popular products
            return await self._popular_products(limit)

        cf_recs = await self._collaborative_filter(
            user_id,
            limit,
        )
        if not cf_recs:
            return await self._popular_products(limit)
        return cf_recs

    async def get_similar_products(
        self, product_id: UUID, limit: int = 8
    ) -> list[dict]:
        """Category + attribute based similarity for 'You may also like' sections."""
        cache_key = f"recs:similar:{product_id}:{limit}"
        cached = await self._cache_get(cache_key)
        if cached:
            return cached

        # Products in same category, sorted by purchase frequency
        product = await self._db.get(
            Product,
            product_id,
        )
        if not product:
            return []

        result = await self._db.execute(
            select(Product.id, func.count(BehaviorEvent.id).label("score"))
            .join(BehaviorEvent, BehaviorEvent.product_id == Product.id, isouter=True)
            .where(
                Product.category_id == product.category_id,
                Product.id != product_id,
                Product.is_active,
                BehaviorEvent.event_type == EventType.PURCHASE,
            )
            .group_by(Product.id)
            .order_by(func.count(BehaviorEvent.id).desc())
            .limit(limit)
        )
        recs = [
            {
                "product_id": str(row.id),
                "score": float(row.score or 0),
                "strategy": "category",
            }
            for row in result.all()
        ]
        await self._cache_set(
            cache_key,
            recs,
            ttl=300,
        )
        return recs

    # ── Strategies ────────────────────────────────────────────────────────────
    async def _popular_products(self, limit: int) -> list[dict]:
        """Top-N products by weighted interaction score in the last 30 days."""
        cache_key = f"recs:popular:{limit}"
        cached = await self._cache_get(cache_key)
        if cached:
            return cached

        since = datetime.now(UTC) - timedelta(days=30)
        result = await self._db.execute(
            select(
                BehaviorEvent.product_id,
                func.count(BehaviorEvent.id).label("count"),
            )
            .where(
                BehaviorEvent.product_id.isnot(None),
                BehaviorEvent.event_type == EventType.PURCHASE,
                BehaviorEvent.created_at >= since,
            )
            .group_by(BehaviorEvent.product_id)
            .order_by(func.count(BehaviorEvent.id).desc())
            .limit(limit)
        )
        recs = [
            {
                "product_id": str(row.product_id),
                "score": float(row.count),
                "strategy": "popular",
            }
            for row in result.all()
        ]
        await self._cache_set(cache_key, recs, ttl=600)
        return recs

    async def _collaborative_filter(self, user_id: UUID, limit: int) -> list[dict]:
        """
        Memory-based collaborative filtering using cosine similarity.

        Steps:
          1. Build a user × product implicit feedback matrix
          2. Compute cosine similarity between the target user and all others
          3. Find top-K similar users
          4. Score unseen products by weighted neighbor interactions
          5. Return top-N products
        """
        cache_key = f"recs:cf:{user_id}:{limit}"
        cached = await self._cache_get(cache_key)
        if cached:
            return cached

        since = datetime.now(UTC) - timedelta(days=90)

        # Load interaction events for all users in the window
        result = await self._db.execute(
            select(
                BehaviorEvent.user_id,
                BehaviorEvent.product_id,
                BehaviorEvent.event_type,
                func.count(BehaviorEvent.id).label("count"),
            )
            .where(
                BehaviorEvent.user_id.isnot(None),
                BehaviorEvent.product_id.isnot(None),
                BehaviorEvent.event_type.in_(list(EVENT_WEIGHTS.keys())),
                BehaviorEvent.created_at >= since,
            )
            .group_by(
                BehaviorEvent.user_id,
                BehaviorEvent.product_id,
                BehaviorEvent.event_type,
            )
        )
        rows = result.all()

        if not rows:
            return []

        # Build DataFrame
        df = pd.DataFrame(
            rows,
            columns=[
                "user_id",
                "product_id",
                "event_type",
                "count",
            ],
        )
        df["weight"] = df["event_type"].map(EVENT_WEIGHTS).fillna(1.0)
        df["score"] = df["count"] * df["weight"]

        # Aggregate to user × product matrix
        matrix_df = (
            df.groupby(["user_id", "product_id"])["score"]
            .sum()
            .reset_index()
            .pivot(
                index="user_id",
                columns="product_id",
                values="score",
            )
            .fillna(0)
        )

        user_id_str = str(user_id)
        if user_id_str not in matrix_df.index:
            return []

        # Cosine similarity
        user_vectors = matrix_df.values
        user_index = list(matrix_df.index).index(user_id_str)
        similarities = cosine_similarity(
            user_vectors[user_index : user_index + 1], user_vectors
        )[0]

        # Top-10 similar users (exclude self)
        top_k = min(10, len(similarities) - 1)
        similar_indices = np.argsort(similarities)[::-1][1 : top_k + 1]
        similar_users = [matrix_df.index[i] for i in similar_indices]
        similar_weights = [similarities[i] for i in similar_indices]

        # Products already interacted with by target user
        seen_products = set(matrix_df.columns[matrix_df.loc[user_id_str] > 0])

        # Score unseen products
        product_scores: dict[str, float] = {}
        for neighbor, weight in zip(similar_users, similar_weights):
            neighbor_row = matrix_df.loc[neighbor]
            for product_id_str, score in neighbor_row.items():
                if score > 0 and str(product_id_str) not in seen_products:
                    product_scores[str(product_id_str)] = (
                        product_scores.get(str(product_id_str), 0) + score * weight
                    )

        sorted_products = sorted(
            product_scores.items(), key=lambda x: x[1], reverse=True
        )[:limit]
        recs = [
            {"product_id": pid, "score": score, "strategy": "collaborative_filter"}
            for pid, score in sorted_products
        ]

        await self._cache_set(cache_key, recs, ttl=300)
        return recs

    async def _count_user_interactions(self, user_id: UUID) -> int:
        result = await self._db.execute(
            select(func.count(BehaviorEvent.id)).where(BehaviorEvent.user_id == user_id)
        )
        return result.scalar_one() or 0

    # ── Cache helpers ─────────────────────────────────────────────────────────
    async def _cache_get(self, key: str) -> list | None:
        if not self._redis:
            return None
        try:
            data = await self._redis.get(key)
            return json.loads(data) if data else None
        except Exception as exc:
            logger.warning("Redis cache get failed: %s", exc)
            return None

    async def _cache_set(self, key: str, value: list, ttl: int = 300) -> None:
        if not self._redis:
            return
        try:
            await self._redis.setex(key, ttl, json.dumps(value))
        except Exception as exc:
            logger.warning("Redis cache set failed: %s", exc)
