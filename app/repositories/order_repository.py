"""Order aggregate persistence queries."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from sqlalchemy.orm.interfaces import ORMOption

from app.models.catalog.product import Product
from app.models.enums.order import OrderStatus
from app.models.enums.payment import PaymentStatus
from app.models.orders.order import Order
from app.models.orders.order_fulfillment import OrderFulfillment
from app.models.orders.order_item import OrderItem
from app.models.payments.payment import Payment
from app.repositories.base import BaseRepository, PageResult


def _order_options() -> list[ORMOption]:
    return [
        selectinload(Order.items)
        .selectinload(OrderItem.product)
        .selectinload(Product.images),
        selectinload(Order.items).selectinload(OrderItem.variant),
        selectinload(Order.fulfillments).selectinload(OrderFulfillment.vendor),
        selectinload(Order.fulfillments)
        .selectinload(OrderFulfillment.items)
        .selectinload(OrderItem.product)
        .selectinload(Product.images),
        selectinload(Order.fulfillments)
        .selectinload(OrderFulfillment.items)
        .selectinload(OrderItem.variant),
        selectinload(Order.payment),
        selectinload(Order.shipment),
        selectinload(Order.coupon),
    ]


class OrderRepository(BaseRepository[Order]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(Order, db)

    async def get_by_order_number(
        self,
        order_number: str,
        *,
        with_details: bool = True,
    ) -> Order | None:
        stmt = select(Order).where(Order.order_number == order_number.strip())
        if with_details:
            stmt = stmt.options(*_order_options())

        result = await self._db.execute(stmt)
        return result.unique().scalar_one_or_none()

    async def get_with_details(
        self,
        order_id: UUID,
        *,
        for_update: bool = False,
    ) -> Order | None:
        return await self.get_by_id(
            order_id,
            options=_order_options(),
            for_update=for_update,
        )

    async def get_for_user(
        self,
        order_id: UUID,
        user_id: UUID,
        *,
        with_details: bool = True,
    ) -> Order | None:
        stmt = select(Order).where(
            Order.id == order_id,
            Order.user_id == user_id,
        )
        if with_details:
            stmt = stmt.options(*_order_options())

        result = await self._db.execute(stmt)
        return result.unique().scalar_one_or_none()

    async def get_user_orders(
        self,
        user_id: UUID,
        page: int = 1,
        page_size: int = 10,
        status_filter: OrderStatus | None = None,
    ) -> PageResult[Order]:
        filters = [Order.user_id == user_id]
        if status_filter is not None:
            filters.append(Order.status == status_filter)

        return await self.paginate(
            page=page,
            page_size=page_size,
            filters=filters,
            order_by=Order.created_at.desc(),
            options=_order_options(),
        )

    async def get_pending_orders(self, limit: int = 100) -> list[Order]:
        return await self.get_all(
            filters=[Order.status.in_([OrderStatus.PENDING, OrderStatus.CONFIRMED])],
            order_by=Order.created_at.asc(),
            options=[selectinload(Order.items)],
            limit=limit,
        )

    async def get_stale_unpaid_orders(
        self,
        cutoff: datetime,
        *,
        limit: int = 100,
    ) -> list[UUID]:
        """Return IDs of old unfulfilled/unpaid orders eligible for cancellation."""
        paid_statuses = [
            PaymentStatus.SUCCEEDED,
            PaymentStatus.PARTIALLY_REFUNDED,
            PaymentStatus.REFUNDED,
        ]
        blocked_fulfillment_statuses = [
            OrderStatus.PROCESSING,
            OrderStatus.SHIPPED,
            OrderStatus.DELIVERED,
            OrderStatus.REFUNDED,
        ]
        stmt = (
            select(Order.id)
            .where(
                Order.status.in_([OrderStatus.PENDING, OrderStatus.CONFIRMED]),
                Order.created_at <= cutoff,
                ~Order.payment.has(Payment.status.in_(paid_statuses)),
                ~Order.fulfillments.any(
                    OrderFulfillment.status.in_(blocked_fulfillment_statuses)
                ),
                ~Order.fulfillments.any(
                    and_(
                        OrderFulfillment.status != OrderStatus.CANCELLED,
                        OrderFulfillment.payment_status.in_(paid_statuses),
                    )
                ),
                ~Order.shipment.has(),
            )
            .order_by(Order.created_at.asc())
            .limit(limit)
        )
        result = await self._db.execute(stmt)
        return list(result.scalars().all())

    async def count_by_status(self) -> dict[str, int]:
        result = await self._db.execute(
            select(Order.status, func.count(Order.id)).group_by(Order.status)
        )
        return {
            status.value if isinstance(status, OrderStatus) else str(status): int(count)
            for status, count in result.all()
        }

    async def get_by_user_idempotency_key(
        self, user_id: UUID, idempotency_key: str
    ) -> Order | None:
        result = await self._db.execute(
            select(Order)
            .where(
                Order.user_id == user_id,
                Order.idempotency_key == idempotency_key,
            )
            .options(*_order_options())
        )
        return result.unique().scalar_one_or_none()

    async def order_number_exists(self, order_number: str) -> bool:
        return await self.exists([Order.order_number == order_number.strip()])
