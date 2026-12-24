"""Test environment defaults that do not require external services."""

import os

os.environ.setdefault(
    "SECRET_KEY",
    "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
)
os.environ.setdefault("POSTGRES_PASSWORD", "test-password")
os.environ.setdefault("RABBITMQ_PASSWORD", "test-password")
os.environ.setdefault("ELASTICSEARCH_ENABLED", "false")
os.environ.setdefault("ENABLE_RATE_LIMITING", "false")
os.environ.setdefault("LOGIN_THROTTLE_ENABLED", "false")
