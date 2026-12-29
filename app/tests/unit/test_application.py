from datetime import timedelta

from app.core.config.settings import settings
from app.main import app
from app.workers.tasks import celery_app


def test_openapi_contains_complete_domain_and_ml_routes():
    paths = app.openapi()["paths"]
    expected = {
        "/api/v1/coupons",
        "/api/v1/products/{product_id}/reviews",
        "/api/v1/shipments/orders/{order_id}",
        "/api/v1/recommendations",
        "/api/v1/recommendations/status",
    }
    assert expected.issubset(paths)


def test_ml_training_task_routes_to_dedicated_queue():
    route = celery_app.conf.task_routes["app.workers.tasks.train_recommendation_model"]
    assert route["queue"] == "ml"
    assert "train-recommendation-model-nightly" in celery_app.conf.beat_schedule


def test_stale_unpaid_order_expiry_is_scheduled():
    entry = celery_app.conf.beat_schedule["expire-stale-unpaid-orders"]
    assert entry["task"] == "app.workers.tasks.expire_stale_unpaid_orders"
    assert entry["schedule"] == timedelta(
        minutes=settings.UNPAID_ORDER_EXPIRY_INTERVAL_MINUTES
    )
