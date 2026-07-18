"""Vendor-owned fulfillment persistence queries."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.catalog.product import Product
from app.models.orders.order import Order
from app.models.orders.order_fulfillment import OrderFulfillment
from app.models.orders.order_item import OrderItem
from app.repositories.base import BaseRepository


def _fulfillment_options():
    return [
        selectinload(OrderFulfillment.vendor),
        selectinload(OrderFulfillment.items)
        .selectinload(OrderItem.product)
        .selectinload(Product.images),
        selectinload(OrderFulfillment.items).selectinload(OrderItem.variant),
        selectinload(OrderFulfillment.order).selectinload(Order.payment),
    ]


class OrderFulfillmentRepository(BaseRepository[OrderFulfillment]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(OrderFulfillment, db)

    async def get_for_vendor_order(
        self,
        vendor_id: UUID,
        order_id: UUID,
        *,
        for_update: bool = False,
    ) -> OrderFulfillment | None:
        fulfillments = await self.list_for_vendor_order(
            vendor_id,
            order_id,
            for_update=for_update,
        )
        return fulfillments[0] if fulfillments else None

    async def list_for_vendor_order(
        self,
        vendor_id: UUID,
        order_id: UUID,
        *,
        for_update: bool = False,
    ) -> list[OrderFulfillment]:
        """Return every legacy/current fulfillment for one store in an order."""
        stmt = (
            select(OrderFulfillment)
            .where(
                OrderFulfillment.vendor_id == vendor_id,
                OrderFulfillment.order_id == order_id,
            )
            .options(*_fulfillment_options())
            .order_by(OrderFulfillment.created_at, OrderFulfillment.id)
        )
        if for_update:
            stmt = stmt.with_for_update()
        result = await self._db.execute(stmt)
        return list(result.unique().scalars().all())

    async def list_for_order(
        self,
        order_id: UUID,
        *,
        for_update: bool = False,
    ) -> list[OrderFulfillment]:
        stmt = (
            select(OrderFulfillment)
            .where(OrderFulfillment.order_id == order_id)
            .options(*_fulfillment_options())
            .order_by(OrderFulfillment.created_at, OrderFulfillment.id)
        )
        if for_update:
            stmt = stmt.with_for_update()
        result = await self._db.execute(stmt)
        return list(result.unique().scalars().all())
