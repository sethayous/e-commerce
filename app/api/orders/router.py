"""Customer order lifecycle and administrative status endpoints."""

from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.common import paginated_payload
from app.api.contracts import OrderStatusRequest
from app.core.database.session import get_db
from app.core.security.dependencies import AdminUser, CurrentUser
from app.models.enums.order import OrderStatus
from app.schemas.common import PaginatedResponse
from app.schemas.order import CheckoutRequest, OrderResponse
from app.services.order_service import OrderService

router = APIRouter(prefix="/orders", tags=["Orders"])


@router.post(
    "/checkout", response_model=OrderResponse, status_code=status.HTTP_201_CREATED
)
async def checkout(
    payload: CheckoutRequest,
    current_user: CurrentUser,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: AsyncSession = Depends(get_db),
):
    return await OrderService(db).checkout(
        current_user.id,
        payload,
        idempotency_key=idempotency_key,
    )


@router.get("", response_model=PaginatedResponse[OrderResponse])
async def list_orders(
    current_user: CurrentUser,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=100),
    order_status: OrderStatus | None = Query(default=None, alias="status"),
    db: AsyncSession = Depends(get_db),
):
    result = await OrderService(db).list_user_orders(
        current_user.id,
        page=page,
        page_size=page_size,
        status=order_status,
    )
    return paginated_payload(result, OrderResponse)


@router.get("/{order_id}", response_model=OrderResponse)
async def get_order(
    order_id: UUID, current_user: CurrentUser, db: AsyncSession = Depends(get_db)
):
    return await OrderService(db).get_order(order_id, user_id=current_user.id)


@router.post("/{order_id}/cancel", response_model=OrderResponse)
async def cancel_order(
    order_id: UUID, current_user: CurrentUser, db: AsyncSession = Depends(get_db)
):
    return await OrderService(db).cancel_order(
        order_id,
        current_user.id,
        performed_by=current_user.id,
    )


@router.post("/{order_id}/confirm", response_model=OrderResponse)
async def confirm_order(
    order_id: UUID, current_user: AdminUser, db: AsyncSession = Depends(get_db)
):
    return await OrderService(db).confirm_order(order_id, performed_by=current_user.id)


@router.patch("/{order_id}/status", response_model=OrderResponse)
async def set_order_status(
    order_id: UUID,
    payload: OrderStatusRequest,
    current_user: AdminUser,
    db: AsyncSession = Depends(get_db),
):
    return await OrderService(db).set_status(
        order_id,
        payload.status,
        performed_by=current_user.id,
    )
