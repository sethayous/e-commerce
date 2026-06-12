"""
Celery worker configuration and background task definitions.

Tasks are organized by domain:
  - Email notifications
  - Analytics event processing
  - Recommendation model training
  - Inventory alerts
  - Payment webhooks

To start the worker:
    celery -A app.workers.celery_app worker --loglevel=info --queues=default,emails,ml

To start the scheduler (beat):
    celery -A app.workers.celery_app beat --loglevel=info
"""

from __future__ import annotations

import logging

from celery import Celery
from celery.schedules import crontab

from app.core.config.settings import settings

logger = logging.getLogger(__name__)

# ── Celery app ────────────────────────────────────────────────────────────────
celery_app = Celery(
    "ecommerce",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
    include=[
        "app.workers.tasks",
    ],
)

celery_app.conf.update(
    # Serialization
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    # Timezone
    timezone="UTC",
    enable_utc=True,
    # Reliability
    task_acks_late=True,  # ack after task completes (requeue on crash)
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,  # fair dispatch
    # Result expiry
    result_expires=3600,
    # Routing
    task_routes={
        "app.workers.tasks.send_order_confirmation_email": {"queue": "emails"},
        "app.workers.tasks.send_welcome_email": {"queue": "emails"},
        "app.workers.tasks.train_recommendation_model": {"queue": "ml"},
        "app.workers.tasks.process_payment_webhook": {"queue": "payments"},
        "app.workers.tasks.*": {"queue": "default"},
    },
    # Periodic tasks (beat schedule)
    beat_schedule={
        "train-recommendation-model-nightly": {
            "task": "app.workers.tasks.train_recommendation_model",
            "schedule": crontab(hour=2, minute=0),  # 02:00 UTC daily
        },
        "check-low-inventory-hourly": {
            "task": "app.workers.tasks.check_low_inventory",
            "schedule": crontab(minute=0),  # every hour
        },
        "cleanup-expired-carts-daily": {
            "task": "app.workers.tasks.cleanup_expired_carts",
            "schedule": crontab(hour=3, minute=0),
        },
    },
)


# ── Task definitions ──────────────────────────────────────────────────────────


@celery_app.task(
    name="app.workers.tasks.send_order_confirmation_email", bind=True, max_retries=3
)
def send_order_confirmation_email(self, order_id: str) -> dict:
    """Send order confirmation email after successful checkout."""
    try:
        logger.info("Sending order confirmation email for order %s", order_id)
        # TODO: Integrate with SendGrid / SES
        # 1. Load order from DB (create a sync DB session for Celery)
        # 2. Render email template
        # 3. Send via SMTP
        return {"status": "sent", "order_id": order_id}
    except Exception as exc:
        logger.error("Failed to send order confirmation: %s", exc)
        raise self.retry(exc=exc, countdown=60 * (self.request.retries + 1))


@celery_app.task(name="app.workers.tasks.send_welcome_email", bind=True, max_retries=3)
def send_welcome_email(self, user_id: str) -> dict:
    """Send welcome email to newly registered users."""
    try:
        logger.info("Sending welcome email to user %s", user_id)
        return {"status": "sent", "user_id": user_id}
    except Exception as exc:
        raise self.retry(exc=exc, countdown=30)


@celery_app.task(name="app.workers.tasks.track_purchase_event", bind=True)
def track_purchase_event(self, order_id: str) -> dict:
    """Persist purchase analytics events for all items in the order."""
    logger.info("Tracking purchase events for order %s", order_id)
    # Load order items and insert BehaviorEvent rows for each product
    return {"status": "tracked", "order_id": order_id}


@celery_app.task(name="app.workers.tasks.train_recommendation_model", bind=True)
def train_recommendation_model(self) -> dict:
    """
    Nightly task: retrain collaborative filtering model.
    Saves updated model artifacts to Redis / object storage.
    """
    logger.info("Starting recommendation model training")
    # 1. Load interaction matrix from DB
    # 2. Fit sklearn / PyTorch model
    # 3. Save model to Redis / S3
    # 4. Invalidate cached recommendations
    return {"status": "trained"}


@celery_app.task(name="app.workers.tasks.check_low_inventory")
def check_low_inventory() -> dict:
    """Alert vendors when stock falls below reorder_point."""
    logger.info("Checking low inventory levels")
    # Query inventory WHERE quantity_available <= reorder_point
    # Send alerts to vendors
    return {"status": "checked"}


@celery_app.task(name="app.workers.tasks.cleanup_expired_carts")
def cleanup_expired_carts() -> dict:
    """Delete guest carts older than 30 days."""
    logger.info("Cleaning up expired carts")
    return {"status": "cleaned"}


@celery_app.task(
    name="app.workers.tasks.process_payment_webhook", bind=True, max_retries=5
)
def process_payment_webhook(self, provider: str, event_data: dict) -> dict:
    """Process asynchronous payment webhook events (Stripe, PayPal, etc.)."""
    try:
        logger.info("Processing %s webhook", provider)
        # Verify signature, update payment status, trigger fulfillment
        return {"status": "processed", "provider": provider}
    except Exception as exc:
        raise self.retry(exc=exc, countdown=2**self.request.retries * 10)
