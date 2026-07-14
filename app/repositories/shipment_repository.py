"""Shipment persistence queries."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.shipping.shipment import Shipment
from app.repositories.base import BaseRepository


class ShipmentRepository(BaseRepository[Shipment]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(Shipment, db)

    async def get_by_order_id(self, order_id: UUID) -> Shipment | None:
        result = await self._db.execute(
            select(Shipment)
            .where(Shipment.order_id == order_id)
            .options(selectinload(Shipment.order))
        )
        return result.scalar_one_or_none()

    async def get_by_tracking_number(self, tracking_number: str) -> Shipment | None:
        result = await self._db.execute(
            select(Shipment)
            .where(Shipment.tracking_number == tracking_number.strip())
            .options(selectinload(Shipment.order))
        )
        return result.scalar_one_or_none()

    async def list_in_transit(self, *, limit: int = 100) -> list[Shipment]:
        return await self.get_all(
            filters=[
                Shipment.shipped_at.is_not(None),
                Shipment.delivered_at.is_(None),
            ],
            order_by=Shipment.shipped_at.asc(),
            options=[selectinload(Shipment.order)],
            limit=limit,
        )
