"""Shipment lifecycle service."""

from __future__ import annotations

from datetime import UTC, datetime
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
from app.services.order_service import OrderService


def _normalize_datetime(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


class ShipmentService:
    """Create and update one shipment per order."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db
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
        order = await self._orders.get_with_details(shipment.order_id)
        if order is not None and order.status in {
            OrderStatus.CANCELLED,
            OrderStatus.REFUNDED,
        }:
            raise ValidationException(
                f"Shipment cannot be updated for an order in '{order.status}' status"
            )

        values = payload.model_dump(exclude_unset=True)
        if not values:
            raise ValidationException("At least one shipment field must be provided")

        if "shipped_at" in values:
            new_shipped_at = values["shipped_at"]
            if new_shipped_at is None and shipment.shipped_at is not None:
                raise ValidationException("shipped_at cannot be cleared")
            if (
                new_shipped_at is not None
                and shipment.shipped_at is not None
                and _normalize_datetime(new_shipped_at)
                < _normalize_datetime(shipment.shipped_at)
            ):
                raise ValidationException("shipped_at cannot be moved earlier")
        if "delivered_at" in values:
            new_delivered_at = values["delivered_at"]
            if new_delivered_at is None and shipment.delivered_at is not None:
                raise ValidationException("delivered_at cannot be cleared")
            if (
                new_delivered_at is not None
                and shipment.delivered_at is not None
                and _normalize_datetime(new_delivered_at)
                < _normalize_datetime(shipment.delivered_at)
            ):
                raise ValidationException("delivered_at cannot be moved earlier")

        self._validate_timeline(
            values.get("shipped_at", shipment.shipped_at),
            values.get("estimated_delivery", shipment.estimated_delivery),
            values.get("delivered_at", shipment.delivered_at),
        )
        shipment = await self._shipments.update(shipment, values)

        if order is not None:
            await self._sync_order_status(order, shipment)
        return shipment

    async def list_in_transit(self, *, limit: int = 100) -> list[Shipment]:
        return await self._shipments.list_in_transit(limit=limit)

    @staticmethod
    def _validate_timeline(shipped_at, estimated_delivery, delivered_at) -> None:
        shipped = _normalize_datetime(shipped_at)
        estimated = _normalize_datetime(estimated_delivery)
        delivered = _normalize_datetime(delivered_at)
        if shipped is not None and estimated is not None and estimated < shipped:
            raise ValidationException(
                "estimated_delivery cannot be earlier than shipped_at"
            )
        if delivered is not None and shipped is None:
            raise ValidationException("delivered_at requires shipped_at")
        if shipped is not None and delivered is not None and delivered < shipped:
            raise ValidationException("delivered_at cannot be earlier than shipped_at")

    async def _sync_order_status(self, order, shipment: Shipment) -> None:
        await OrderService(self._db).sync_shipment_status(
            order.id,
            shipped_at=shipment.shipped_at,
            delivered_at=shipment.delivered_at,
        )
