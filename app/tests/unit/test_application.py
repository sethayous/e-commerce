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
