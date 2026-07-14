"""Authenticated shopping-cart endpoints."""

from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.contracts import CartQuantityRequest, CouponCodeRequest
from app.core.database.session import get_db
from app.core.security.dependencies import CurrentUser
from app.schemas.cart import CartItemRequest, CartResponse
from app.services.cart_service import CartService

router = APIRouter(prefix="/cart", tags=["Cart"])


@router.get("", response_model=CartResponse)
async def get_cart(current_user: CurrentUser, db: AsyncSession = Depends(get_db)):
    return await CartService(db).get_cart(current_user.id)


@router.post("/items", response_model=CartResponse, status_code=status.HTTP_201_CREATED)
async def add_item(
    payload: CartItemRequest,
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db),
):
    service = CartService(db)
    await service.add_item(current_user.id, payload)
    return await service.get_cart(current_user.id)


@router.patch("/items/{item_id}", response_model=CartResponse)
async def update_item(
    item_id: UUID,
    payload: CartQuantityRequest,
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db),
):
    service = CartService(db)
    await service.update_item_quantity(current_user.id, item_id, payload.quantity)
    return await service.get_cart(current_user.id)


@router.delete("/items/{item_id}", response_model=CartResponse)
async def remove_item(
    item_id: UUID,
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db),
):
    service = CartService(db)
    await service.remove_item(
        current_user.id,
        item_id,
    )
    return await service.get_cart(current_user.id)


@router.post("/coupon", response_model=CartResponse)
async def apply_coupon(
    payload: CouponCodeRequest,
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db),
):
    return await CartService(db).apply_coupon(current_user.id, payload.code)


@router.delete("/coupon", response_model=CartResponse)
async def remove_coupon(current_user: CurrentUser, db: AsyncSession = Depends(get_db)):
    return await CartService(db).remove_coupon(current_user.id)


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
async def clear_cart(
    current_user: CurrentUser, db: AsyncSession = Depends(get_db)
) -> None:
    await CartService(db).clear(current_user.id)
