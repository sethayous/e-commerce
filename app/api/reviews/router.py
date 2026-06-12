"""
Product Reviews API endpoints.

GET  /api/v1/products/{product_id}/reviews       – paginated approved reviews
POST /api/v1/products/{product_id}/reviews       – submit a review (auth required)
POST /api/v1/reviews/{review_id}/helpful         – mark a review helpful
GET  /api/v1/reviews/{review_id}                 – get a single review

Admin:
PATCH /api/v1/reviews/{review_id}/moderate       – approve/reject a review
"""

from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database.session import get_db
from app.core.exceptions.http import NotFoundException
from app.core.security.dependencies import AdminUser, CurrentUser
from app.services.review_service import ReviewService

router = APIRouter(prefix="/reviews", tags=["Reviews"])


# ── Pydantic schemas (inline for brevity — move to schemas/ in production) ─────
from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime


class ReviewCreate(BaseModel):
    product_id: UUID
    rating: int = Field(ge=1, le=5)
    title: Optional[str] = Field(default=None, max_length=200)
    body: Optional[str] = None


class ReviewResponse(BaseModel):
    model_config = {"from_attributes": True}
    id: UUID
    user_id: UUID
    product_id: UUID
    rating: int
    title: Optional[str]
    body: Optional[str]
    is_verified_purchase: bool
    is_approved: bool
    helpful_votes: int
    created_at: datetime


# ── Product-scoped review endpoints (mounted on products router too) ───────────

async def list_product_reviews(
    product_id: UUID,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Paginated list of approved reviews for a product."""
    service = ReviewService(db)
    result = await service.list_reviews(product_id, page=page, page_size=page_size)
    return {
        **result,
        "items": [ReviewResponse.model_validate(r) for r in result["items"]],
    }


async def create_product_review(
    product_id: UUID,
    payload: ReviewCreate,
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db),
) -> ReviewResponse:
    """Submit a review for a product."""
    service = ReviewService(db)
    review = await service.submit_review(
        user_id=current_user.id,
        product_id=product_id,
        rating=payload.rating,
        title=payload.title,
        body=payload.body,
    )
    return ReviewResponse.model_validate(review)


# ── Standalone review endpoints ────────────────────────────────────────────────

@router.post(
    "/{review_id}/helpful",
    status_code=status.HTTP_200_OK,
    summary="Mark a review as helpful",
)
async def mark_helpful(
    review_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> dict:
    service = ReviewService(db)
    review = await service.mark_helpful(review_id, user_id=None)
    return {"review_id": str(review_id), "helpful_votes": review.helpful_votes}


@router.patch(
    "/{review_id}/moderate",
    response_model=ReviewResponse,
    summary="Approve or reject a review (Admin only)",
)
async def moderate_review(
    review_id: UUID,
    approved: bool,
    current_user: AdminUser,
    db: AsyncSession = Depends(get_db),
) -> ReviewResponse:
    service = ReviewService(db)
    review = await service.moderate_review(review_id, approved=approved)
    return ReviewResponse.model_validate(review)
