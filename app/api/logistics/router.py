"""Shipment tracking and administrative logistics endpoints."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database.session import get_db
from app.core.security.dependencies import AdminUser, CurrentUser
from app.schemas.shipment import (
    ShipmentCreateRequest,
    ShipmentResponse,
    ShipmentUpdateRequest,
)
from app.services.order_service import OrderService
from app.services.shipment_service import ShipmentService

router = APIRouter(prefix="/shipments", tags=["Shipments"])


@router.get("/orders/{order_id}", response_model=ShipmentResponse)
async def get_order_shipment(
    order_id: UUID, current_user: CurrentUser, db: AsyncSession = Depends(get_db)
):
    await OrderService(db).get_order(order_id, user_id=current_user.id)
    return await ShipmentService(db).get_for_order(order_id)


@router.post("", response_model=ShipmentResponse, status_code=status.HTTP_201_CREATED)
async def create_shipment(
    payload: ShipmentCreateRequest,
    current_user: AdminUser,
    db: AsyncSession = Depends(get_db),
):
    return await ShipmentService(db).create(payload)


@router.patch("/{shipment_id}", response_model=ShipmentResponse)
async def update_shipment(
    shipment_id: UUID,
    payload: ShipmentUpdateRequest,
    current_user: AdminUser,
    db: AsyncSession = Depends(get_db),
):
    return await ShipmentService(db).update(shipment_id, payload)


@router.get("", response_model=list[ShipmentResponse])
async def list_in_transit(
    current_user: AdminUser,
    limit: int = Query(default=100, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
):
    return await ShipmentService(db).list_in_transit(limit=limit)
