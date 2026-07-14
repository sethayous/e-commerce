"""Cross-router dependency factories."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database.redis import get_redis
from app.core.database.session import get_db
from app.ml.recommenders.engine import RecommendationEngine
from app.services.recommendation_service import RecommendationService


async def get_recommendation_engine(
    db: Annotated[AsyncSession, Depends(get_db)],
    redis: Annotated[Redis, Depends(get_redis)],
) -> RecommendationEngine:
    return RecommendationEngine(db, redis)


RecommendationEngineDep = Annotated[
    RecommendationEngine,
    Depends(get_recommendation_engine),
]


async def get_recommendation_service(
    db: Annotated[AsyncSession, Depends(get_db)],
    engine: RecommendationEngineDep,
) -> RecommendationService:
    return RecommendationService(db, engine)


RecommendationServiceDep = Annotated[
    RecommendationService,
    Depends(get_recommendation_service),
]
