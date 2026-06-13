"""Order domain repository with user and admin queries."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.enums.order import OrderStatus
from app.models.orders.order import Order
from app.repositories.base import BaseRepository


class OrderRepository(BaseRepository[Order]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(Order, db)

    async def get_by_order_number(self, order_number: str) -> Order | None:
        result = await self._db.execute(
            select(Order)
            .where(Order.order_number == order_number)
            .options(selectinload(Order.items), selectinload(Order.payment))
        )
        return result.scalar_one_or_none()

    async def get_with_details(self, order_id: UUID) -> Order | None:
        result = await self._db.execute(
            select(Order)
            .where(Order.id == order_id)
            .options(
                selectinload(Order.items),
                selectinload(Order.payment),
                selectinload(Order.shipment),
            )
        )
        return result.scalar_one_or_none()

    async def get_user_orders(
        self,
        user_id: UUID,
        page: int = 1,
        page_size: int = 10,
        status_filter: OrderStatus | None = None,
    ) -> dict:
        filters = [Order.user_id == user_id]
        if status_filter:
            filters.append(Order.status == status_filter)
        return await self.paginate(
            page=page,
            page_size=page_size,
            filters=filters,
            order_by=Order.created_at.desc(),
        )

    async def get_pending_orders(self, limit: int = 100) -> list[Order]:
        """Used by Celery tasks and admin dashboard."""
        result = await self._db.execute(
            select(Order)
            .where(Order.status.in_([OrderStatus.PENDING, OrderStatus.CONFIRMED]))
            .options(selectinload(Order.items))
            .order_by(Order.created_at.asc())
            .limit(limit)
        )
        return list(result.scalars().all())

    async def count_by_status(self) -> dict[str, int]:
        """Return counts grouped by order status. Used by admin dashboard."""
        from sqlalchemy import func

        result = await self._db.execute(
            select(Order.status, func.count(Order.id).label("count")).group_by(
                Order.status
            )
        )
        return {row.status: row.count for row in result.all()}
