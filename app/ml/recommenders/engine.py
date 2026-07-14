"""Online recommendation serving without heavyweight ML dependencies.

Training happens in the dedicated ML worker. The API process only reads
precomputed rankings from Redis or the atomic on-disk artifact and falls back
to bounded SQL queries when no trained bundle is available.
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, ClassVar
from uuid import UUID

from redis.asyncio import Redis
from sqlalchemy import and_, case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config.settings import settings
from app.ml.artifacts import load_bundle
from app.models.analytics.behavior_event import BehaviorEvent
from app.models.catalog.product import Product
from app.models.enums.analytics import EventType

logger = logging.getLogger(__name__)

_ACTIVE_VERSION_KEY = "ml:recommendations:active_version"
_KEY_PREFIX = "ml:recommendations"


class RecommendationEngine:
    """Serve precomputed hybrid recommendations with graceful fallbacks."""

    _artifact_cache: ClassVar[dict[str, Any] | None] = None
    _artifact_mtime_ns: ClassVar[int | None] = None
    _artifact_cached_path: ClassVar[Path | None] = None
    _artifact_lock: ClassVar[threading.Lock] = threading.Lock()

    def __init__(
        self,
        db: AsyncSession,
        redis_client: Redis | None = None,
        *,
        artifact_path: Path | None = None,
    ) -> None:
        self._db = db
        self._redis = redis_client
        self._artifact_path = artifact_path or settings.ML_ARTIFACT_PATH

    async def recommend(
        self,
        user_id: UUID | None = None,
        limit: int = settings.RECOMMENDATION_BATCH_SIZE,
    ) -> list[dict[str, Any]]:
        """Return personalized results, then popularity-based results."""
        bounded_limit = self._bounded_limit(limit)
        if user_id is not None:
            cached = await self._read_redis_ranking(f"user:{user_id}")
            if cached:
                active = await self._active_only(cached, bounded_limit)
                if active:
                    return active

        popular = await self._read_redis_ranking("popular")
        if popular:
            active = await self._active_only(popular, bounded_limit)
            if active:
                return active

        bundle = await self._load_artifact()
        if bundle:
            if user_id is not None:
                personalized = self._ranking_from_bundle(
                    bundle.get("users", {}).get(str(user_id))
                )
                if personalized:
                    active = await self._active_only(personalized, bounded_limit)
                    if active:
                        return active
            artifact_popular = self._ranking_from_bundle(bundle.get("popular"))
            if artifact_popular:
                active = await self._active_only(artifact_popular, bounded_limit)
                if active:
                    return active

        return await self._sql_personalized_fallback(user_id, bounded_limit)

    async def similar_products(
        self,
        product_id: UUID,
        limit: int = 8,
    ) -> list[dict[str, Any]]:
        """Return precomputed item-to-item neighbors or a category fallback."""
        bounded_limit = self._bounded_limit(limit)
        cached = await self._read_redis_ranking(f"product:{product_id}")
        if cached:
            active = await self._active_only(cached, bounded_limit)
            if active:
                return active

        bundle = await self._load_artifact()
        if bundle:
            ranking = self._ranking_from_bundle(
                bundle.get("products", {}).get(str(product_id))
            )
            if ranking:
                active = await self._active_only(ranking, bounded_limit)
                if active:
                    return active

        return await self._sql_similar_fallback(product_id, bounded_limit)

    # Compatibility aliases for earlier callers.
    get_recommendations = recommend
    get_similar_products = similar_products

    async def status(self) -> dict[str, Any]:
        """Return the active serving source and non-sensitive model metadata."""
        version: str | None = None
        if self._redis is not None:
            try:
                version = await self._redis.get(_ACTIVE_VERSION_KEY)
            except Exception as exc:  # Redis is optional for serving.
                logger.warning("Could not read ML version from Redis: %s", exc)

        bundle = await self._load_artifact()
        return {
            "ready": bool(version or bundle),
            "active_version": version or (bundle or {}).get("version"),
            "generated_at": (bundle or {}).get("generated_at"),
            "metrics": (bundle or {}).get("metrics", {}),
            "source": "redis" if version else "artifact" if bundle else "sql_fallback",
        }

    async def _read_redis_ranking(self, suffix: str) -> list[dict[str, Any]]:
        if self._redis is None:
            return []
        try:
            version = await self._redis.get(_ACTIVE_VERSION_KEY)
            if not version:
                return []
            raw = await self._redis.get(f"{_KEY_PREFIX}:{version}:{suffix}")
            if not raw:
                return []
            parsed = json.loads(raw)
            return self._ranking_from_bundle(parsed)
        except Exception as exc:
            logger.warning("Recommendation Redis read failed; using fallback: %s", exc)
            return []

    async def _load_artifact(self) -> dict[str, Any] | None:
        try:
            stat = await asyncio.to_thread(self._artifact_path.stat)
        except FileNotFoundError:
            return None
        except OSError as exc:
            logger.warning(
                "Could not inspect ML artifact %s: %s", self._artifact_path, exc
            )
            return None

        cls = type(self)
        if (
            cls._artifact_cache is not None
            and cls._artifact_cached_path == self._artifact_path
            and cls._artifact_mtime_ns == stat.st_mtime_ns
        ):
            return cls._artifact_cache

        try:
            return await asyncio.to_thread(
                self._load_artifact_synchronously,
                self._artifact_path,
                stat.st_mtime_ns,
            )
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            logger.exception("Could not load recommendation artifact: %s", exc)
            return None

    @classmethod
    def _load_artifact_synchronously(
        cls,
        path: Path,
        expected_mtime_ns: int,
    ) -> dict[str, Any] | None:
        with cls._artifact_lock:
            latest_mtime_ns = path.stat().st_mtime_ns
            if (
                cls._artifact_cache is not None
                and cls._artifact_cached_path == path
                and cls._artifact_mtime_ns == latest_mtime_ns
            ):
                return cls._artifact_cache
            bundle = load_bundle(path)
            cls._artifact_cache = bundle
            cls._artifact_cached_path = path
            cls._artifact_mtime_ns = latest_mtime_ns or expected_mtime_ns
            return bundle

    async def _active_only(
        self,
        ranking: list[dict[str, Any]],
        limit: int,
    ) -> list[dict[str, Any]]:
        candidates = ranking[: min(len(ranking), max(limit * 3, limit))]
        if not candidates:
            return []
        ids = [UUID(str(item["product_id"])) for item in candidates]
        result = await self._db.execute(
            select(Product.id).where(
                Product.id.in_(ids),
                Product.is_active.is_(True),
            )
        )
        active_ids = set(result.scalars().all())
        return [
            item for item in candidates if UUID(str(item["product_id"])) in active_ids
        ][:limit]

    async def _sql_personalized_fallback(
        self,
        user_id: UUID | None,
        limit: int,
    ) -> list[dict[str, Any]]:
        seen_ids: set[UUID] = set()
        category_ids: list[UUID] = []
        if user_id is not None:
            recent = await self._db.execute(
                select(BehaviorEvent.product_id, Product.category_id)
                .join(Product, Product.id == BehaviorEvent.product_id)
                .where(
                    BehaviorEvent.user_id == user_id,
                    BehaviorEvent.product_id.is_not(None),
                    Product.is_active.is_(True),
                )
                .order_by(BehaviorEvent.created_at.desc())
                .limit(100)
            )
            for product_id, category_id in recent.all():
                if product_id is not None:
                    seen_ids.add(product_id)
                if category_id is not None and category_id not in category_ids:
                    category_ids.append(category_id)

        since = datetime.now(UTC) - timedelta(days=30)
        weighted_score = func.coalesce(
            func.sum(
                case(
                    (BehaviorEvent.event_type == EventType.PURCHASE, 5.0),
                    (BehaviorEvent.event_type == EventType.ADD_TO_CART, 3.0),
                    (BehaviorEvent.event_type == EventType.WISHLIST, 2.0),
                    (BehaviorEvent.event_type == EventType.CLICK, 1.5),
                    (BehaviorEvent.event_type == EventType.VIEW, 1.0),
                    else_=0.0,
                )
            ),
            0.0,
        )
        stmt = (
            select(Product.id, weighted_score.label("score"))
            .outerjoin(
                BehaviorEvent,
                and_(
                    BehaviorEvent.product_id == Product.id,
                    BehaviorEvent.created_at >= since,
                ),
            )
            .where(Product.is_active.is_(True))
        )
        if category_ids:
            stmt = stmt.where(Product.category_id.in_(category_ids))
        if seen_ids:
            stmt = stmt.where(Product.id.not_in(seen_ids))
        result = await self._db.execute(
            stmt.group_by(Product.id)
            .order_by(weighted_score.desc(), Product.average_rating.desc(), Product.id)
            .limit(limit)
        )
        strategy = "behavior_popular_fallback" if category_ids else "popular_fallback"
        return [
            {
                "product_id": str(product_id),
                "score": float(score or 0.0),
                "strategy": strategy,
            }
            for product_id, score in result.all()
        ]

    async def _sql_similar_fallback(
        self,
        product_id: UUID,
        limit: int,
    ) -> list[dict[str, Any]]:
        source = await self._db.get(Product, product_id)
        if source is None or not source.is_active:
            return []
        purchase_count = func.count(BehaviorEvent.id)
        result = await self._db.execute(
            select(Product.id, purchase_count.label("score"))
            .outerjoin(
                BehaviorEvent,
                and_(
                    BehaviorEvent.product_id == Product.id,
                    BehaviorEvent.event_type == EventType.PURCHASE,
                ),
            )
            .where(
                Product.category_id == source.category_id,
                Product.id != product_id,
                Product.is_active.is_(True),
            )
            .group_by(Product.id)
            .order_by(purchase_count.desc(), Product.average_rating.desc(), Product.id)
            .limit(limit)
        )
        return [
            {
                "product_id": str(candidate_id),
                "score": float(score or 0.0),
                "strategy": "category_fallback",
            }
            for candidate_id, score in result.all()
        ]

    @staticmethod
    def _ranking_from_bundle(value: Any) -> list[dict[str, Any]]:
        if not isinstance(value, list):
            return []
        output: list[dict[str, Any]] = []
        for item in value:
            if not isinstance(item, dict) or not item.get("product_id"):
                continue
            try:
                UUID(str(item["product_id"]))
                score = float(item.get("score", 0.0))
            except (TypeError, ValueError):
                continue
            output.append(
                {
                    "product_id": str(item["product_id"]),
                    "score": max(0.0, score),
                    "strategy": str(item.get("strategy", "hybrid")),
                }
            )
        return output

    @staticmethod
    def _bounded_limit(limit: int) -> int:
        return max(1, min(int(limit), settings.ML_MAX_RECOMMENDATIONS, 100))
