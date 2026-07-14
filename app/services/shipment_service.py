"""Shipment lifecycle service."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions.http import (
    ConflictException,
    NotFoundException,
    ValidationException,
)
from app.models.enums.order import OrderStatus
from app.models.shipping.shipment import Shipment
from app.repositories.order_repository import OrderRepository
from app.repositories.shipment_repository import ShipmentRepository
from app.schemas.shipment import ShipmentCreateRequest, ShipmentUpdateRequest


class ShipmentService:
    """Create and update one shipment per order."""

    def __init__(self, db: AsyncSession) -> None:
        self._shipments = ShipmentRepository(db)
        self._orders = OrderRepository(db)

    async def get_for_order(self, order_id: UUID) -> Shipment:
        shipment = await self._shipments.get_by_order_id(order_id)
        if shipment is None:
            raise NotFoundException("Shipment", order_id)
        return shipment

    async def create(self, payload: ShipmentCreateRequest) -> Shipment:
        order = await self._orders.get_with_details(payload.order_id)
        if order is None:
            raise NotFoundException("Order", payload.order_id)
        if await self._shipments.get_by_order_id(payload.order_id):
            raise ConflictException("A shipment already exists for this order")
        if order.status not in {
            OrderStatus.CONFIRMED,
            OrderStatus.PROCESSING,
            OrderStatus.SHIPPED,
        }:
            raise ValidationException(
                f"Order in '{order.status}' status cannot be shipped"
            )

        self._validate_timeline(
            payload.shipped_at,
            payload.estimated_delivery,
            payload.delivered_at,
        )
        shipment = await self._shipments.create(**payload.model_dump())
        await self._sync_order_status(order, shipment)
        return shipment

    async def update(
        self,
        shipment_id: UUID,
        payload: ShipmentUpdateRequest,
    ) -> Shipment:
        shipment = await self._shipments.get_by_id(shipment_id)
        if shipment is None:
            raise NotFoundException("Shipment", shipment_id)

        values = payload.model_dump(exclude_unset=True)
        if not values:
            raise ValidationException("At least one shipment field must be provided")
        self._validate_timeline(
            values.get("shipped_at", shipment.shipped_at),
            values.get("estimated_delivery", shipment.estimated_delivery),
            values.get("delivered_at", shipment.delivered_at),
        )
        shipment = await self._shipments.update(shipment, values)

        order = await self._orders.get_with_details(shipment.order_id)
        if order is not None:
            await self._sync_order_status(order, shipment)
        return shipment

    async def list_in_transit(self, *, limit: int = 100) -> list[Shipment]:
        return await self._shipments.list_in_transit(limit=limit)

    @staticmethod
    def _validate_timeline(shipped_at, estimated_delivery, delivered_at) -> None:
        if (
            shipped_at is not None
            and estimated_delivery is not None
            and estimated_delivery < shipped_at
        ):
            raise ValidationException(
                "estimated_delivery cannot be earlier than shipped_at"
            )
        if delivered_at is not None and shipped_at is None:
            raise ValidationException("delivered_at requires shipped_at")
        if (
            shipped_at is not None
            and delivered_at is not None
            and delivered_at < shipped_at
        ):
            raise ValidationException("delivered_at cannot be earlier than shipped_at")

    async def _sync_order_status(self, order, shipment: Shipment) -> None:
        if shipment.delivered_at is not None:
            order.status = OrderStatus.DELIVERED
        elif shipment.shipped_at is not None:
            order.status = OrderStatus.SHIPPED
        elif order.status == OrderStatus.CONFIRMED:
            order.status = OrderStatus.PROCESSING
        await self._orders.update(order, refresh=False)
