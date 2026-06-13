"""
Analytics Service.

Tracks user behavior events and provides aggregated analytics data
for the admin dashboard.

Architecture note:
  - Event writes are fire-and-forget (non-blocking via background tasks)
  - Heavy aggregation queries are cached in Redis with a 5-minute TTL
  - The behavior_events table is append-only (never updated/deleted)
  - For high-volume production, route writes through Kafka → ClickHouse
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.analytics.behavior_event import BehaviorEvent
from app.models.enums.analytics import EventType
from app.models.enums.order import OrderStatus
from app.models.orders.order import Order

logger = logging.getLogger(__name__)


class AnalyticsService:
    def __init__(self, db: AsyncSession, redis_client=None) -> None:
        self._db = db
        self._redis = redis_client

    # ── Event ingestion ───────────────────────────────────────────────────────

    async def track(
        self,
        event_type: EventType,
        *,
        user_id: UUID | None = None,
        product_id: UUID | None = None,
        session_id: str | None = None,
        metadata: dict | None = None,
    ) -> None:
        """
        Append a behavior event. Lightweight – just an INSERT.
        Called from API routes; returns immediately.
        """
        event = BehaviorEvent(
            event_type=event_type,
            user_id=user_id,
            product_id=product_id,
            session_id=session_id,
            event_data=metadata or {},
        )
        self._db.add(event)
        # flush without committing – committed by the request's get_db dependency
        await self._db.flush()

    # ── Dashboard metrics ─────────────────────────────────────────────────────

    async def get_revenue_summary(self, days: int = 30) -> dict:
        """
        Revenue summary for the last N days.
        Returns daily revenue, total revenue, order count, AOV.
        """
        cache_key = f"analytics:revenue:{days}"
        cached = await self._cache_get(cache_key)
        if cached:
            return cached

        since = datetime.now(UTC) - timedelta(days=days)

        # Total revenue & order count
        result = await self._db.execute(
            select(
                func.coalesce(func.sum(Order.total_amount), 0).label("total_revenue"),
                func.count(Order.id).label("order_count"),
            ).where(
                Order.status.in_(
                    [OrderStatus.CONFIRMED, OrderStatus.SHIPPED, OrderStatus.DELIVERED]
                ),
                Order.created_at >= since,
            )
        )
        row = result.one()

        # Daily breakdown (raw SQL for readability)
        daily_result = await self._db.execute(
            text("""
                SELECT
                    DATE_TRUNC('day', created_at AT TIME ZONE 'UTC') AS day,
                    COUNT(*) AS orders,
                    SUM(total_amount) AS revenue
                FROM orders
                WHERE status IN ('confirmed', 'shipped', 'delivered')
                  AND created_at >= :since
                GROUP BY 1
                ORDER BY 1
            """),
            {"since": since},
        )
        daily = [
            {
                "date": str(d.day.date()),
                "orders": d.orders,
                "revenue": float(d.revenue or 0),
            }
            for d in daily_result.all()
        ]

        total_revenue = float(row.total_revenue or 0)
        order_count = row.order_count or 0
        aov = total_revenue / order_count if order_count > 0 else 0.0

        summary = {
            "period_days": days,
            "total_revenue": total_revenue,
            "order_count": order_count,
            "average_order_value": round(aov, 2),
            "daily_breakdown": daily,
        }

        await self._cache_set(cache_key, summary, ttl=300)
        return summary

    async def get_top_products(self, days: int = 30, limit: int = 10) -> list[dict]:
        """Top-selling products by revenue."""
        cache_key = f"analytics:top_products:{days}:{limit}"
        cached = await self._cache_get(cache_key)
        if cached:
            return cached

        since = datetime.now(UTC) - timedelta(days=days)
        result = await self._db.execute(
            text("""
                SELECT
                    oi.product_id,
                    oi.product_name,
                    SUM(oi.quantity) AS units_sold,
                    SUM(oi.total_price) AS revenue
                FROM order_items oi
                JOIN orders o ON o.id = oi.order_id
                WHERE o.status IN ('confirmed', 'shipped', 'delivered')
                  AND o.created_at >= :since
                GROUP BY oi.product_id, oi.product_name
                ORDER BY revenue DESC
                LIMIT :limit
            """),
            {"since": since, "limit": limit},
        )
        data = [
            {
                "product_id": str(r.product_id),
                "product_name": r.product_name,
                "units_sold": r.units_sold,
                "revenue": float(r.revenue or 0),
            }
            for r in result.all()
        ]
        await self._cache_set(cache_key, data, ttl=300)
        return data

    async def get_funnel_metrics(self, days: int = 7) -> dict:
        """
        Conversion funnel: Views → Add-to-Cart → Purchase.
        Shows drop-off rates at each stage.
        """
        cache_key = f"analytics:funnel:{days}"
        cached = await self._cache_get(cache_key)
        if cached:
            return cached

        since = datetime.now(UTC) - timedelta(days=days)
        result = await self._db.execute(
            select(
                BehaviorEvent.event_type,
                func.count(BehaviorEvent.id).label("count"),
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

        counts = {row.event_type: row.count for row in result.all()}
        views = counts.get(EventType.VIEW, 0)
        atc = counts.get(EventType.ADD_TO_CART, 0)
        purchases = counts.get(EventType.PURCHASE, 0)

        funnel = {
            "period_days": days,
            "stages": [
                {"name": "Product Views", "count": views, "conversion_rate": 100.0},
                {
                    "name": "Add to Cart",
                    "count": atc,
                    "conversion_rate": round(atc / views * 100, 2) if views else 0,
                },
                {
                    "name": "Purchase",
                    "count": purchases,
                    "conversion_rate": round(purchases / views * 100, 2)
                    if views
                    else 0,
                },
            ],
            "cart_abandonment_rate": round((1 - purchases / atc) * 100, 2)
            if atc
            else 0,
        }

        await self._cache_set(cache_key, funnel, ttl=300)
        return funnel

    async def get_customer_metrics(self, days: int = 30) -> dict:
        """New vs returning customers, active users."""
        cache_key = f"analytics:customers:{days}"
        cached = await self._cache_get(cache_key)
        if cached:
            return cached

        since = datetime.now(UTC) - timedelta(days=days)

        from app.models import User

        new_users = await self._db.execute(
            select(func.count(User.id)).where(User.created_at >= since)
        )
        active_users = await self._db.execute(
            select(func.count(func.distinct(BehaviorEvent.user_id))).where(
                BehaviorEvent.user_id.isnot(None),
                BehaviorEvent.created_at >= since,
            )
        )

        data = {
            "period_days": days,
            "new_customers": new_users.scalar_one() or 0,
            "active_customers": active_users.scalar_one() or 0,
        }
        await self._cache_set(cache_key, data, ttl=300)
        return data

    # ── Cache helpers ─────────────────────────────────────────────────────────

    async def _cache_get(self, key: str) -> dict | list | None:
        if not self._redis:
            return None
        try:
            raw = await self._redis.get(key)
            return json.loads(raw) if raw else None
        except Exception as exc:
            logger.warning("Analytics cache get error: %s", exc)
            return None

    async def _cache_set(self, key: str, value: dict | list, ttl: int = 300) -> None:
        if not self._redis:
            return
        try:
            await self._redis.setex(key, ttl, json.dumps(value, default=str))
        except Exception as exc:
            logger.warning("Analytics cache set error: %s", exc)
