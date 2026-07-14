"""Personalized and item-to-item recommendation endpoints."""

from uuid import UUID

from fastapi import APIRouter, Query

from app.api.dependencies import RecommendationEngineDep, RecommendationServiceDep
from app.core.security.dependencies import CurrentUser
from app.schemas.recommendation import RecommendationResponse

router = APIRouter(prefix="/recommendations", tags=["Recommendations"])


@router.get("", response_model=RecommendationResponse)
async def personalized(
    current_user: CurrentUser,
    service: RecommendationServiceDep,
    limit: int = Query(default=10, ge=1, le=100),
):
    return await service.personalized(
        current_user.id,
        limit=limit,
    )


@router.get("/similar/{product_id}", response_model=RecommendationResponse)
async def similar(
    product_id: UUID,
    service: RecommendationServiceDep,
    limit: int = Query(default=10, ge=1, le=100),
):
    return await service.similar_products(
        product_id,
        limit=limit,
    )


@router.get("/status")
async def recommendation_status(
    current_user: CurrentUser,
    engine: RecommendationEngineDep,
) -> dict:
    """Expose the active model version and aggregate training metrics."""
    del current_user
    return await engine.status()
