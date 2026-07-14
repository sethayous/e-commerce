"""Product-review submission, ownership, voting, and moderation endpoints."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.common import paginated_payload
from app.api.contracts import ReviewModerationRequest, ReviewSubmissionRequest
from app.core.database.session import get_db
from app.core.security.dependencies import AdminUser, CurrentUser
from app.schemas.common import PaginatedResponse
from app.schemas.review import ReviewResponse, ReviewUpdateRequest
from app.services.review_service import ReviewService

router = APIRouter(tags=["Reviews"])


@router.get(
    "/products/{product_id}/reviews", response_model=PaginatedResponse[ReviewResponse]
)
async def list_product_reviews(
    product_id: UUID,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    result = await ReviewService(db).list_reviews(
        product_id,
        page=page,
        page_size=page_size,
        approved_only=True,
    )
    return paginated_payload(result, ReviewResponse)


@router.post(
    "/products/{product_id}/reviews",
    response_model=ReviewResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_product_review(
    product_id: UUID,
    payload: ReviewSubmissionRequest,
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db),
):
    return await ReviewService(db).submit_review(
        current_user.id,
        product_id,
        payload.rating,
        payload.title,
        payload.body,
    )


@router.patch("/reviews/{review_id}", response_model=ReviewResponse)
async def update_review(
    review_id: UUID,
    payload: ReviewUpdateRequest,
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db),
):
    return await ReviewService(db).update(review_id, current_user.id, payload)


@router.delete("/reviews/{review_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_review(
    review_id: UUID, current_user: CurrentUser, db: AsyncSession = Depends(get_db)
) -> None:
    await ReviewService(db).delete(review_id, current_user.id)


@router.post("/reviews/{review_id}/helpful", response_model=ReviewResponse)
async def mark_helpful(
    review_id: UUID, current_user: CurrentUser, db: AsyncSession = Depends(get_db)
):
    return await ReviewService(db).mark_helpful(review_id, current_user.id)


@router.patch("/reviews/{review_id}/moderation", response_model=ReviewResponse)
async def moderate_review(
    review_id: UUID,
    payload: ReviewModerationRequest,
    current_user: AdminUser,
    db: AsyncSession = Depends(get_db),
):
    return await ReviewService(db).moderate_review(review_id, payload.approved)
