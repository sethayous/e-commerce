"""Recommendations API."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database.session import get_db
from app.ml.recommenders.engine import RecommendationEngine
from app.schemas.recommendation import RecommendationResponse

router = APIRouter(
    prefix="/recommendations",
    tags=["Recommendations"],
)


@router.get(
    "",
    response_model=RecommendationResponse,
    summary="Personalized product recommendations",
)
async def get_recommendations(
    limit: int = Query(default=10, ge=1, le=20),
    db: AsyncSession = Depends(get_db),
):
    engine = RecommendationEngine(db)
    recs = await engine.get_recommendations(
        user_id=None,
        limit=limit,
    )
    return RecommendationResponse(
        recommendations=recs,
        count=len(
            recs,
        ),
    )
