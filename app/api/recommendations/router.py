"""Personalized and item-to-item recommendation endpoints."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database.session import get_db
from app.core.security.dependencies import CurrentUser
from app.schemas.recommendation import RecommendationResponse
from app.services.recommendation_service import RecommendationService

router = APIRouter(prefix="/recommendations", tags=["Recommendations"])


@router.get("", response_model=RecommendationResponse)
async def personalized(current_user: CurrentUser, limit: int = Query(default=10, ge=1, le=100), db: AsyncSession = Depends(get_db)):
    return await RecommendationService(db).personalized(current_user.id, limit=limit)


@router.get("/similar/{product_id}", response_model=RecommendationResponse)
async def similar(product_id: UUID, limit: int = Query(default=10, ge=1, le=100), db: AsyncSession = Depends(get_db)):
    return await RecommendationService(db).similar_products(product_id, limit=limit)
