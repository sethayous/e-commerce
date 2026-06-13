"""Orders API."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.database.session import get_db
from app.core.exceptions.http import NotFoundException
from app.core.security.dependencies import CurrentUser
from app.models.orders.order import Order
from app.schemas.order import CheckoutRequest, OrderResponse
from app.services.order_service import OrderService

router = APIRouter(prefix="/orders", tags=["Orders"])


@router.post(
    "/checkout", response_model=OrderResponse, status_code=status.HTTP_201_CREATED
)
async def checkout(
    payload: CheckoutRequest,
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db),
):
    order = await OrderService(db).checkout(current_user.id, payload)
    return OrderResponse.model_validate(order)


@router.get("", summary="List current user orders")
async def list_orders(
    page: int = Query(default=1, ge=1),
    current_user: CurrentUser = None,
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Order)
        .where(Order.user_id == current_user.id)
        .options(selectinload(Order.items))
        .order_by(Order.created_at.desc())
        .offset((page - 1) * 10)
        .limit(10)
    )
    orders = result.scalars().all()
    return {"items": [OrderResponse.model_validate(o) for o in orders], "page": page}


@router.get("/{order_id}", response_model=OrderResponse)
async def get_order(
    order_id: UUID, current_user: CurrentUser, db: AsyncSession = Depends(get_db)
):
    result = await db.execute(
        select(Order)
        .where(Order.id == order_id, Order.user_id == current_user.id)
        .options(selectinload(Order.items))
    )
    order = result.scalar_one_or_none()
    if not order:
        raise NotFoundException("Order", order_id)
    return OrderResponse.model_validate(order)


@router.post("/{order_id}/cancel", response_model=OrderResponse)
async def cancel_order(
    order_id: UUID, current_user: CurrentUser, db: AsyncSession = Depends(get_db)
):
    order = await OrderService(db).cancel_order(order_id, current_user.id)
    return OrderResponse.model_validate(order)
