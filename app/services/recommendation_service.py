"""Recommendation orchestration with an optional ML-engine adapter."""

from __future__ import annotations

import inspect
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions.http import NotFoundException, ValidationException
from app.repositories.analytics_repository import BehaviorEventRepository
from app.repositories.product_repository import ProductRepository
from app.schemas.recommendation import RecommendationItem, RecommendationResponse


class RecommendationService:
    """Use an injected ML engine and retain deterministic SQL fallbacks."""

    def __init__(self, db: AsyncSession, engine=None) -> None:
        self._products = ProductRepository(db)
        self._events = BehaviorEventRepository(db)
        self._engine = engine

    async def similar_products(
        self,
        product_id: UUID,
        *,
        limit: int = 10,
    ) -> RecommendationResponse:
        self._validate_limit(limit)
        product = await self._products.get_by_id(product_id)
        if product is None:
            raise NotFoundException("Product", product_id)

        engine_result = await self._call_engine(
            "similar_products",
            product_id=product_id,
            limit=limit,
        )
        if engine_result is not None:
            return self._normalize(
                engine_result,
                strategy="content",
                limit=limit,
            )

        page = await self._products.search(
            category_id=product.category_id,
            active_only=True,
            page=1,
            page_size=min(limit + 1, 100),
            sort_by="average_rating",
            sort_dir="desc",
        )
        candidates = [item for item in page["items"] if item.id != product_id][:limit]
        recommendations = [
            RecommendationItem(
                product_id=item.id,
                score=max(0.0, 1.0 - index * 0.05),
                strategy="category_fallback",
            )
            for index, item in enumerate(candidates)
        ]
        return RecommendationResponse(
            recommendations=recommendations,
            count=len(recommendations),
        )

    async def personalized(
        self,
        user_id: UUID,
        *,
        limit: int = 10,
    ) -> RecommendationResponse:
        self._validate_limit(limit)
        engine_result = await self._call_engine(
            "recommend",
            user_id=user_id,
            limit=limit,
        )
        if engine_result is not None:
            return self._normalize(
                engine_result,
                strategy="personalized",
                limit=limit,
            )

        recent_ids = await self._events.recent_product_ids_for_user(
            user_id,
            limit=50,
        )
        recent = await self._products.get_by_ids(
            recent_ids,
            active_only=True,
            include_catalog=False,
        )
        category_ids = []
        for product in recent:
            if product.category_id not in category_ids:
                category_ids.append(product.category_id)

        recommendations: list[RecommendationItem] = []
        seen = set(recent_ids)
        for category_id in category_ids:
            page = await self._products.search(
                category_id=category_id,
                active_only=True,
                page=1,
                page_size=min(limit * 2, 100),
                sort_by="average_rating",
                sort_dir="desc",
            )
            for product in page["items"]:
                if product.id in seen:
                    continue
                seen.add(product.id)
                recommendations.append(
                    RecommendationItem(
                        product_id=product.id,
                        score=max(0.1, 1.0 - len(recommendations) * 0.05),
                        strategy="behavior_category_fallback",
                    )
                )
                if len(recommendations) >= limit:
                    break
            if len(recommendations) >= limit:
                break

        if len(recommendations) < limit:
            featured = await self._products.get_featured(limit=limit * 2)
            for product in featured:
                if product.id in seen:
                    continue
                seen.add(product.id)
                recommendations.append(
                    RecommendationItem(
                        product_id=product.id,
                        score=0.1,
                        strategy="featured_fallback",
                    )
                )
                if len(recommendations) >= limit:
                    break

        return RecommendationResponse(
            recommendations=recommendations,
            count=len(recommendations),
        )

    async def _call_engine(self, method_name: str, **kwargs):
        if self._engine is None or not hasattr(self._engine, method_name):
            return None
        result = getattr(self._engine, method_name)(**kwargs)
        return await result if inspect.isawaitable(result) else result

    @staticmethod
    def _normalize(
        result,
        *,
        strategy: str,
        limit: int,
    ) -> RecommendationResponse:
        if isinstance(result, RecommendationResponse):
            limited = result.recommendations[:limit]
            return RecommendationResponse(
                recommendations=limited,
                count=len(limited),
            )

        items = []
        for entry in result or []:
            if isinstance(entry, RecommendationItem):
                items.append(entry)
                continue
            if isinstance(entry, dict):
                product_id = entry.get("product_id") or entry.get("id")
                score = entry.get("score", 0.0)
                item_strategy = entry.get("strategy", strategy)
            else:
                product_id = getattr(entry, "product_id", getattr(entry, "id", None))
                score = getattr(entry, "score", 0.0)
                item_strategy = getattr(entry, "strategy", strategy)
            if product_id is not None:
                items.append(
                    RecommendationItem(
                        product_id=product_id,
                        score=float(score),
                        strategy=str(item_strategy),
                    )
                )
            if len(items) >= limit:
                break
        return RecommendationResponse(recommendations=items, count=len(items))

    @staticmethod
    def _validate_limit(limit: int) -> None:
        if not 1 <= limit <= 100:
            raise ValidationException("limit must be between 1 and 100")
