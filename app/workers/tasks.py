"""Celery application and production-safe background tasks."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from datetime import timedelta
from typing import Any, AsyncIterator

import redis.asyncio as aioredis
from celery import Celery
from celery.schedules import crontab
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config.settings import settings

logger = logging.getLogger(__name__)

celery_app = Celery(
    "ecommerce",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.EFFECTIVE_CELERY_RESULT_BACKEND,
    include=["app.workers.tasks"],
)
celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    broker_connection_retry_on_startup=True,
    result_expires=3600,
    task_routes={
        "app.workers.tasks.send_order_confirmation_email": {"queue": "emails"},
        "app.workers.tasks.send_welcome_email": {"queue": "emails"},
        "app.workers.tasks.train_recommendation_model": {"queue": "ml"},
        "app.workers.tasks.process_payment_webhook": {"queue": "payments"},
        "app.workers.tasks.send_order_status_push": {"queue": "default"},
        "app.workers.tasks.*": {"queue": "default"},
    },
    beat_schedule={
        "train-recommendation-model-nightly": {
            "task": "app.workers.tasks.train_recommendation_model",
            "schedule": crontab(hour=2, minute=0),
        },
        "check-low-inventory-hourly": {
            "task": "app.workers.tasks.check_low_inventory",
            "schedule": crontab(minute=0),
        },
        "cleanup-expired-carts-daily": {
            "task": "app.workers.tasks.cleanup_expired_carts",
            "schedule": crontab(hour=3, minute=0),
        },
        "expire-stale-unpaid-orders": {
            "task": "app.workers.tasks.expire_stale_unpaid_orders",
            "schedule": timedelta(
                minutes=settings.UNPAID_ORDER_EXPIRY_INTERVAL_MINUTES
            ),
        },
    },
)


def _run(coro):
    return asyncio.run(coro)


@asynccontextmanager
async def _task_session() -> AsyncIterator[AsyncSession]:
    """Create a loop-local, non-pooled engine for a Celery task invocation."""
    engine = create_async_engine(
        settings.ASYNC_DATABASE_URL,
        poolclass=NullPool,
        pool_pre_ping=True,
    )
    factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    try:
        async with factory() as session:
            try:
                yield session
                await session.commit()
            except BaseException:
                await session.rollback()
                raise
    finally:
        await engine.dispose()


@celery_app.task(
    name="app.workers.tasks.train_recommendation_model",
    bind=True,
    max_retries=3,
    autoretry_for=(),
)
def train_recommendation_model(self) -> dict[str, Any]:
    """Train, persist, and publish the hybrid recommendation bundle."""

    async def execute() -> dict[str, Any]:
        # Lazy import keeps scipy/sklearn out of the standard API/worker images.
        from app.ml.training import train_and_publish

        redis = aioredis.from_url(
            settings.REDIS_URL,
            encoding="utf-8",
            decode_responses=True,
            socket_connect_timeout=5,
            socket_timeout=30,
        )
        try:
            async with _task_session() as db:
                return await train_and_publish(db, redis)
        finally:
            await redis.aclose()

    try:
        logger.info("Starting recommendation model training")
        result = _run(execute())
        logger.info("Recommendation model task finished: %s", result.get("status"))
        return result
    except Exception as exc:
        logger.exception("Recommendation model training failed")
        countdown = min(3600, 60 * (2**self.request.retries))
        raise self.retry(exc=exc, countdown=countdown)


@celery_app.task(name="app.workers.tasks.check_low_inventory")
def check_low_inventory() -> dict[str, Any]:
    """Return a bounded low-stock snapshot for alert integrations."""

    async def execute() -> dict[str, Any]:
        from app.repositories.inventory_repository import InventoryRepository

        async with _task_session() as db:
            rows = await InventoryRepository(db).list_low_stock(limit=500)
            return {
                "status": "checked",
                "count": len(rows),
                "items": [
                    {
                        "inventory_id": str(row.id),
                        "variant_id": str(row.variant_id),
                        "available": row.quantity_on_hand - row.quantity_reserved,
                        "reorder_point": row.reorder_point,
                    }
                    for row in rows
                ],
            }

    return _run(execute())


@celery_app.task(name="app.workers.tasks.cleanup_expired_carts")
def cleanup_expired_carts() -> dict[str, Any]:
    """Delete carts whose explicit expiration timestamp has passed."""

    async def execute() -> dict[str, Any]:
        from app.repositories.cart_repository import CartRepository

        async with _task_session() as db:
            deleted = await CartRepository(db).delete_expired()
            return {"status": "cleaned", "deleted": deleted}

    return _run(execute())


@celery_app.task(name="app.workers.tasks.expire_stale_unpaid_orders")
def expire_stale_unpaid_orders() -> dict[str, Any]:
    """Cancel stale unpaid orders and restore their stock and coupons."""
    if not settings.UNPAID_ORDER_EXPIRY_ENABLED:
        return {"status": "skipped", "reason": "unpaid_order_expiry_disabled"}

    async def execute() -> dict[str, Any]:
        from app.services.order_service import OrderService

        async with _task_session() as db:
            result = await OrderService(db).expire_stale_unpaid_orders(
                limit=settings.UNPAID_ORDER_EXPIRY_BATCH_SIZE
            )
            return {"status": "completed", **result}

    return _run(execute())


@celery_app.task(
    name="app.workers.tasks.send_order_confirmation_email",
    bind=True,
    max_retries=3,
)
def send_order_confirmation_email(self, order_id: str) -> dict[str, str]:
    """Integration boundary for the future email provider."""
    del self
    logger.warning("Order email provider is not configured for order %s", order_id)
    return {
        "status": "skipped",
        "reason": "email_provider_not_configured",
        "order_id": order_id,
    }


@celery_app.task(
    name="app.workers.tasks.send_welcome_email",
    bind=True,
    max_retries=3,
)
def send_welcome_email(self, user_id: str) -> dict[str, str]:
    """Integration boundary for the future email provider."""
    del self
    logger.warning("Welcome email provider is not configured for user %s", user_id)
    return {
        "status": "skipped",
        "reason": "email_provider_not_configured",
        "user_id": user_id,
    }


@celery_app.task(name="app.workers.tasks.track_purchase_event")
def track_purchase_event(order_id: str) -> dict[str, Any]:
    """Idempotently record purchase analytics for a paid order."""

    async def execute() -> dict[str, Any]:
        from uuid import UUID

        from app.models.enums.payment import PaymentStatus
        from app.repositories.order_repository import OrderRepository
        from app.services.analytics_service import AnalyticsService

        async with _task_session() as db:
            order = await OrderRepository(db).get_with_details(UUID(order_id))
            if order is None:
                return {"status": "skipped", "reason": "order_not_found"}
            if (
                order.payment is None
                or order.payment.status != PaymentStatus.SUCCEEDED
            ):
                return {"status": "skipped", "reason": "order_not_paid"}
            created = await AnalyticsService(db).record_purchase(order)
            return {
                "status": "recorded",
                "order_id": order_id,
                "events_created": created,
            }

    return _run(execute())


@celery_app.task(
    name="app.workers.tasks.process_payment_webhook",
    bind=True,
    max_retries=5,
)
def process_payment_webhook(
    self,
    provider: str,
    event_data: dict[str, Any],
) -> dict[str, Any]:
    """Reserved hook; verified provider webhooks are handled by the API service."""
    del self, event_data
    return {
        "status": "skipped",
        "reason": "webhook_is_processed_by_provider_endpoint",
        "provider": provider,
    }


@celery_app.task(
    name="app.workers.tasks.send_order_status_push",
    bind=True,
    max_retries=3,
)
def send_order_status_push(
    self, order_id: str, vendor_id: str, fulfillment_status: str
) -> dict[str, Any]:
    """Notify the customer after a vendor advances its store fulfillment."""

    async def execute() -> dict[str, Any]:
        from uuid import UUID

        from sqlalchemy import select
        from sqlalchemy.orm import joinedload

        from app.models.orders.order_fulfillment import OrderFulfillment
        from app.repositories.push_notification_repository import (
            PushNotificationRepository,
        )
        from app.services.push_notification_service import send_fcm_notification

        async with _task_session() as db:
            result = await db.execute(
                select(OrderFulfillment)
                .where(
                    OrderFulfillment.order_id == UUID(order_id),
                    OrderFulfillment.vendor_id == UUID(vendor_id),
                )
                .options(
                    joinedload(OrderFulfillment.order),
                    joinedload(OrderFulfillment.vendor),
                )
            )
            fulfillment = result.scalar_one_or_none()
            if fulfillment is None:
                return {"status": "skipped", "reason": "fulfillment_not_found"}

            tokens = await PushNotificationRepository(db).list_active_tokens(
                fulfillment.order.user_id
            )
            status_value = fulfillment_status.lower()
            title_by_status = {
                "processing": f"Order {fulfillment.order.order_number} is being prepared",
                "shipped": f"Order {fulfillment.order.order_number} has shipped",
                "delivered": f"Order {fulfillment.order.order_number} was delivered",
            }
            body_by_status = {
                "processing": (
                    f"{fulfillment.vendor.full_name} started processing your products."
                ),
                "shipped": f"{fulfillment.vendor.full_name} shipped your products.",
                "delivered": (
                    f"{fulfillment.vendor.full_name} marked your products as delivered."
                ),
            }
            title = title_by_status.get(
                status_value, f"Order {fulfillment.order.order_number} updated"
            )
            body = body_by_status.get(
                status_value,
                f"{fulfillment.vendor.full_name} changed the store status to "
                f"{status_value.replace('_', ' ')}.",
            )
            return await asyncio.to_thread(
                send_fcm_notification,
                tokens=tokens,
                title=title,
                body=body,
                data={
                    "type": "order_status",
                    "order_id": order_id,
                    "vendor_id": vendor_id,
                    "status": status_value,
                    "route": f"/orders/{order_id}",
                },
            )

    try:
        return _run(execute())
    except Exception as exc:
        logger.exception("Order status push failed for order %s", order_id)
        countdown = min(900, 30 * (2**self.request.retries))
        raise self.retry(exc=exc, countdown=countdown)
