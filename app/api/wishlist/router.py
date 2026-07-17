"""Authenticated customer wishlist endpoints."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.common import paginated_payload
from app.core.database.session import get_db
from app.core.security.dependencies import CustomerUser
from app.schemas.common import PaginatedResponse
from app.schemas.wishlist import WishlistIdsResponse, WishlistItemResponse
from app.services.wishlist_service import WishlistService

router = APIRouter(prefix="/wishlist", tags=["Wishlist"])


@router.get("", response_model=PaginatedResponse[WishlistItemResponse])
async def list_wishlist(
    current_user: CustomerUser,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=24, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    result = await WishlistService(db).list_items(
        current_user.id,
        page=page,
        page_size=page_size,
    )
    return paginated_payload(result, WishlistItemResponse)


@router.get("/ids", response_model=WishlistIdsResponse)
async def list_wishlist_product_ids(
    current_user: CustomerUser,
    db: AsyncSession = Depends(get_db),
):
    product_ids = await WishlistService(db).list_product_ids(current_user.id)
    return WishlistIdsResponse(product_ids=product_ids)


@router.post(
    "/{product_id}",
    response_model=WishlistItemResponse,
    status_code=status.HTTP_201_CREATED,
)
async def add_to_wishlist(
    product_id: UUID,
    current_user: CustomerUser,
    db: AsyncSession = Depends(get_db),
):
    return await WishlistService(db).add(current_user.id, product_id)


@router.delete("/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_from_wishlist(
    product_id: UUID,
    current_user: CustomerUser,
    db: AsyncSession = Depends(get_db),
) -> None:
    await WishlistService(db).remove(current_user.id, product_id)
