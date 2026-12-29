"""Behavior-event ingestion and dashboard analytics."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions.http import ValidationException
from app.models.analytics.behavior_event import BehaviorEvent
from app.models.auth.user import User
from app.models.enums.analytics import EventType
from app.models.enums.order import OrderStatus
from app.models.orders.order import Order
from app.models.orders.order_item import OrderItem
from app.repositories.analytics_repository import BehaviorEventRepository
from app.repositories.product_repository import ProductRepository

logger = logging.getLogger(__name__)

_REVENUE_STATUSES = {
    OrderStatus.CONFIRMED,
    OrderStatus.PROCESSING,
    OrderStatus.SHIPPED,
    OrderStatus.DELIVERED,
}


class AnalyticsService:
    """Append behavior events and calculate bounded aggregate reports."""

    def __init__(self, db: AsyncSession, redis_client=None) -> None:
        self._db = db
        self._events = BehaviorEventRepository(db)
        self._redis = redis_client

    async def track(
        self,
        event_type: EventType,
        *,
        user_id: UUID | None = None,
        product_id: UUID | None = None,
        session_id: str | None = None,
        metadata: dict | None = None,
        dedupe_key: str | None = None,
    ) -> None:
        if product_id is not None:
            product = await ProductRepository(self._db).get_by_id(product_id)
            if product is None:
                raise ValidationException("Unknown product_id")
        await self._events.create(
            event_type=event_type,
            user_id=user_id,
            product_id=product_id,
            session_id=session_id.strip() if session_id else None,
            dedupe_key=dedupe_key,
            event_data=metadata or {},
            refresh=False,
        )

    async def record_purchase(self, order: Order) -> int:
        """Record one idempotent purchase event per ordered item.

        Called from server-side paid transitions (online completion, vendor
        KHQR confirmation, and cash-on-delivery collection) rather than from
        untrusted browser payloads.
        """
        created = 0
        for item in sorted(order.items or [], key=lambda entry: str(entry.id)):
            dedupe_key = f"purchase:{order.id}:{item.id}"
            exists = await self._events.exists(
                [BehaviorEvent.dedupe_key == dedupe_key]
            )
            if exists:
                continue
            event_data = {
                "order_id": str(order.id),
                "order_number": order.order_number,
                "variant_id": (
                    str(item.variant_id) if item.variant_id is not None else None
                ),
                "quantity": item.quantity,
                "total_price": str(item.total_price),
            }
            try:
                async with self._db.begin_nested():
                    await self._events.create(
                        event_type=EventType.PURCHASE,
                        user_id=order.user_id,
                        product_id=item.product_id,
                        session_id=None,
                        dedupe_key=dedupe_key,
                        event_data=event_data,
                        refresh=False,
                    )
                created += 1
            except IntegrityError:
                # A concurrent paid transition already recorded this item.
                continue
        return created

    async def get_revenue_summary(self, days: int = 30) -> dict:
        days = self._bounded(days, "days", minimum=1, maximum=366)
        cache_key = f"analytics:revenue:{days}"
        cached = await self._cache_get(cache_key)
        if isinstance(cached, dict):
            return cached

        since = datetime.now(UTC) - timedelta(days=days)
        total_result = await self._db.execute(
            select(
                func.coalesce(func.sum(Order.total_amount), 0),
                func.count(Order.id),
            ).where(
                Order.status.in_(_REVENUE_STATUSES),
                Order.created_at >= since,
            )
        )
        total_revenue, order_count = total_result.one()

        day_column = func.date_trunc("day", Order.created_at).label("day")
        daily_result = await self._db.execute(
            select(
                day_column,
                func.count(Order.id).label("orders"),
                func.coalesce(func.sum(Order.total_amount), 0).label("revenue"),
            )
            .where(
                Order.status.in_(_REVENUE_STATUSES),
                Order.created_at >= since,
            )
            .group_by(day_column)
            .order_by(day_column.asc())
        )
        daily = [
            {
                "date": row.day.date().isoformat(),
                "orders": int(row.orders),
                "revenue": float(row.revenue or 0),
            }
            for row in daily_result.all()
        ]

        total = Decimal(str(total_revenue or 0))
        count = int(order_count or 0)
        summary = {
            "period_days": days,
            "total_revenue": float(total),
            "order_count": count,
            "average_order_value": float(total / count) if count else 0.0,
            "daily_breakdown": daily,
        }
        await self._cache_set(cache_key, summary)
        return summary

    async def get_top_products(
        self,
        days: int = 30,
        limit: int = 10,
    ) -> list[dict]:
        days = self._bounded(days, "days", minimum=1, maximum=366)
        limit = self._bounded(limit, "limit", minimum=1, maximum=100)
        cache_key = f"analytics:top_products:{days}:{limit}"
        cached = await self._cache_get(cache_key)
        if isinstance(cached, list):
            return cached

        since = datetime.now(UTC) - timedelta(days=days)
        result = await self._db.execute(
            select(
                OrderItem.product_id,
                OrderItem.product_name,
                func.sum(OrderItem.quantity).label("units_sold"),
                func.sum(OrderItem.total_price).label("revenue"),
            )
            .join(Order, Order.id == OrderItem.order_id)
            .where(
                Order.status.in_(_REVENUE_STATUSES),
                Order.created_at >= since,
            )
            .group_by(OrderItem.product_id, OrderItem.product_name)
            .order_by(func.sum(OrderItem.total_price).desc())
            .limit(limit)
        )
        data = [
            {
                "product_id": str(row.product_id),
                "product_name": row.product_name,
                "units_sold": int(row.units_sold or 0),
                "revenue": float(row.revenue or 0),
            }
            for row in result.all()
        ]
        await self._cache_set(cache_key, data)
        return data

    async def get_funnel_metrics(self, days: int = 7) -> dict:
        days = self._bounded(days, "days", minimum=1, maximum=366)
        cache_key = f"analytics:funnel:{days}"
        cached = await self._cache_get(cache_key)
        if isinstance(cached, dict):
            return cached

        since = datetime.now(UTC) - timedelta(days=days)
        result = await self._db.execute(
            select(
                BehaviorEvent.event_type,
                func.count(BehaviorEvent.id),
            )
            .where(
                BehaviorEvent.event_type.in_(
                    [
                        EventType.VIEW,
                        EventType.ADD_TO_CART,
                        EventType.PURCHASE,
                    ]
                ),
                BehaviorEvent.created_at >= since,
            )
            .group_by(BehaviorEvent.event_type)
        )
        counts = {event_type: int(count) for event_type, count in result.all()}
        views = counts.get(EventType.VIEW, 0)
        carts = counts.get(EventType.ADD_TO_CART, 0)
        purchases = counts.get(EventType.PURCHASE, 0)

        data = {
            "period_days": days,
            "stages": [
                {"name": "Product Views", "count": views, "conversion_rate": 100.0},
                {
                    "name": "Add to Cart",
                    "count": carts,
                    "conversion_rate": round(carts / views * 100, 2) if views else 0.0,
                },
                {
                    "name": "Purchase",
                    "count": purchases,
                    "conversion_rate": round(purchases / views * 100, 2)
                    if views
                    else 0.0,
                },
            ],
            "cart_abandonment_rate": round(
                max(0.0, 1 - purchases / carts) * 100,
                2,
            )
            if carts
            else 0.0,
        }
        await self._cache_set(cache_key, data)
        return data

    async def get_customer_metrics(self, days: int = 30) -> dict:
        days = self._bounded(days, "days", minimum=1, maximum=366)
        cache_key = f"analytics:customers:{days}"
        cached = await self._cache_get(cache_key)
        if isinstance(cached, dict):
            return cached

        since = datetime.now(UTC) - timedelta(days=days)
        new_result = await self._db.execute(
            select(func.count(User.id)).where(User.created_at >= since)
        )
        active_result = await self._db.execute(
            select(func.count(func.distinct(BehaviorEvent.user_id))).where(
                BehaviorEvent.user_id.is_not(None),
                BehaviorEvent.created_at >= since,
            )
        )
        data = {
            "period_days": days,
            "new_customers": int(new_result.scalar_one() or 0),
            "active_customers": int(active_result.scalar_one() or 0),
        }
        await self._cache_set(cache_key, data)
        return data

    async def _cache_get(self, key: str) -> dict | list | None:
        if self._redis is None:
            return None
        try:
            raw = await self._redis.get(key)
            if raw is None:
                return None
            if isinstance(raw, bytes):
                raw = raw.decode("utf-8")
            return json.loads(raw)
        except Exception:
            logger.warning("Analytics cache read failed", exc_info=True)
            return None

    async def _cache_set(
        self,
        key: str,
        value: dict | list,
        ttl: int = 300,
    ) -> None:
        if self._redis is None:
            return
        try:
            await self._redis.setex(
                key,
                ttl,
                json.dumps(value, default=str),
            )
        except Exception:
            logger.warning("Analytics cache write failed", exc_info=True)

    @staticmethod
    def _bounded(
        value: int,
        name: str,
        *,
        minimum: int,
        maximum: int,
    ) -> int:
        if not minimum <= value <= maximum:
            raise ValidationException(f"{name} must be between {minimum} and {maximum}")
        return value
