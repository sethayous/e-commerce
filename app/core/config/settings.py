"""Typed application settings loaded from environment variables."""

from __future__ import annotations

import json
from functools import lru_cache
from ipaddress import ip_network
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import quote

from pydantic import BeforeValidator, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def _parse_csv(value: Any) -> list[str]:
    if value is None or value == "":
        return []
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return []
        if stripped.startswith("["):
            parsed = json.loads(stripped)
            if not isinstance(parsed, list):
                raise TypeError("Expected a JSON array")
            return [str(item).strip() for item in parsed if str(item).strip()]
        return [item.strip() for item in stripped.split(",") if item.strip()]
    raise TypeError("Expected a comma-separated string or list")


CsvList = Annotated[list[str], BeforeValidator(_parse_csv)]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_ignore_empty=True,
        extra="ignore",
        env_file_encoding="utf-8",
        case_sensitive=True,
    )

    # Application
    APP_NAME: str = "PhsarKhmer Smart E-Commerce Platform"
    APP_VERSION: str = "1.0.0"
    APP_ENV: Literal["development", "test", "staging", "production"] = "development"
    DEBUG: bool = False
    API_V1_PREFIX: str = "/api/v1"
    DOCS_ENABLED: bool = True
    LOG_LEVEL: str = "INFO"
    LOG_FORMAT: Literal["json", "text"] = "text"

    # Security
    SECRET_KEY: SecretStr
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(default=60, gt=0)
    REFRESH_TOKEN_EXPIRE_DAYS: int = Field(default=7, gt=0)
    REFRESH_COOKIE_NAME: str = "refresh_token"
    REFRESH_COOKIE_PATH: str = "/api"
    REFRESH_COOKIE_SECURE: bool = False
    REFRESH_COOKIE_SAMESITE: Literal["lax", "strict"] = "lax"
    REFRESH_COOKIE_DOMAIN: str = ""
    BCRYPT_ROUNDS: int = Field(default=12, ge=10, le=16)
    BACKEND_CORS_ORIGINS: CsvList = []
    ALLOWED_HOSTS: CsvList = [
        "localhost",
        "127.0.0.1",
        "10.0.2.2",
        "host.docker.internal",
        "api",
        "testserver",
    ]
    ENABLE_RATE_LIMITING: bool = True
    RATE_LIMIT_REQUESTS: int = Field(default=100, gt=0)
    RATE_LIMIT_PERIOD: int = Field(default=60, gt=0)
    # Redis-backed failed-login throttling (fails open if Redis is unavailable).
    LOGIN_THROTTLE_ENABLED: bool = True
    LOGIN_MAX_FAILED_ATTEMPTS: int = Field(default=5, ge=1, le=100)
    LOGIN_IP_MAX_FAILED_ATTEMPTS: int = Field(default=20, ge=1, le=1000)
    LOGIN_FAILED_WINDOW_SECONDS: int = Field(default=900, ge=30, le=86400)
    # Only peers in these IP/CIDR ranges may supply X-Forwarded-For.
    TRUSTED_PROXIES: CsvList = []
    ENABLE_SECURITY_HEADERS: bool = True
    # Return stack traces in 500 responses only when explicitly opted in locally.
    EXPOSE_TRACEBACKS: bool = False

    # Database
    POSTGRES_HOST: str = "localhost"
    POSTGRES_PORT: int = Field(default=5432, ge=1, le=65535)
    POSTGRES_DB: str = "ecommerce"
    POSTGRES_USER: str = "ecommerce"
    POSTGRES_PASSWORD: SecretStr
    DB_POOL_SIZE: int = Field(default=10, ge=1)
    DB_MAX_OVERFLOW: int = Field(default=20, ge=0)
    DB_POOL_TIMEOUT_SECONDS: int = Field(default=30, ge=1)
    DB_POOL_RECYCLE_SECONDS: int = Field(default=1800, ge=60)

    # Redis
    REDIS_HOST: str = "localhost"
    REDIS_PORT: int = Field(default=6379, ge=1, le=65535)
    REDIS_PASSWORD: SecretStr = SecretStr("")
    REDIS_DB: int = Field(default=0, ge=0)
    CACHE_TTL_SECONDS: int = Field(default=300, ge=1)

    # Stale unpaid-order expiry (Celery beat)
    UNPAID_ORDER_EXPIRY_ENABLED: bool = True
    UNPAID_ORDER_EXPIRY_MINUTES: int = Field(default=60, ge=1, le=43200)
    UNPAID_ORDER_EXPIRY_BATCH_SIZE: int = Field(default=100, ge=1, le=1000)
    UNPAID_ORDER_EXPIRY_INTERVAL_MINUTES: int = Field(default=15, ge=1, le=60)

    # RabbitMQ / Celery
    RABBITMQ_HOST: str = "localhost"
    RABBITMQ_PORT: int = Field(default=5672, ge=1, le=65535)
    RABBITMQ_USER: str = "ecommerce"
    RABBITMQ_PASSWORD: SecretStr = SecretStr("ecommerce")
    RABBITMQ_VHOST: str = "/"
    CELERY_RESULT_BACKEND: str | None = None

    # Elasticsearch
    ELASTICSEARCH_ENABLED: bool = True
    ELASTICSEARCH_URL: str = "http://localhost:9200"
    ELASTICSEARCH_PRODUCT_INDEX: str = "products"
    ELASTICSEARCH_PRODUCT_SHARDS: int = Field(default=1, ge=1)
    ELASTICSEARCH_PRODUCT_REPLICAS: int = Field(default=0, ge=0)

    # Recommendation engine / ML
    RECOMMENDATION_BATCH_SIZE: int = Field(default=10, ge=1, le=100)
    MIN_INTERACTIONS_FOR_CF: int = Field(default=5, ge=1)
    ML_TRAINING_WINDOW_DAYS: int = Field(default=180, ge=7, le=1095)
    ML_EVENT_HALF_LIFE_DAYS: int = Field(default=45, ge=1, le=365)
    ML_MAX_RECOMMENDATIONS: int = Field(default=100, ge=10, le=500)
    ML_NEIGHBORS_PER_ITEM: int = Field(default=30, ge=2, le=200)
    ML_CACHE_TTL_SECONDS: int = Field(default=172800, ge=300)
    ML_ARTIFACT_DIR: Path = Path("/app/data/ml")
    ML_ARTIFACT_FILENAME: str = "recommendation_bundle.json.gz"

    # Email
    SMTP_HOST: str = "smtp.sendgrid.net"
    SMTP_PORT: int = Field(default=587, ge=1, le=65535)
    SMTP_USER: str = ""
    SMTP_PASSWORD: SecretStr = SecretStr("")
    EMAILS_FROM_EMAIL: str = "noreply@ecommerce.com"
    EMAILS_FROM_NAME: str = "E-Commerce Platform"

    # Storage
    AWS_ACCESS_KEY_ID: str = ""
    AWS_SECRET_ACCESS_KEY: SecretStr = SecretStr("")
    AWS_S3_BUCKET: str = "ecommerce-assets"
    AWS_S3_REGION: str = "ap-southeast-1"
    CDN_BASE_URL: str = ""

    # Payments
    STRIPE_SECRET_KEY: SecretStr = SecretStr("")
    STRIPE_WEBHOOK_SECRET: SecretStr = SecretStr("")
    PAYPAL_CLIENT_ID: str = ""
    PAYPAL_CLIENT_SECRET: SecretStr = SecretStr("")
    PAYPAL_MODE: Literal["sandbox", "live"] = "sandbox"
    # Optional override; blank derives the mode-specific PayPal API host.
    PAYPAL_API_BASE_URL: str = ""
    ABA_PAYWAY_API_KEY: SecretStr = SecretStr("")
    ABA_PAYWAY_MERCHANT_ID: str = ""
    ABA_PAYWAY_MODE: Literal["sandbox", "live"] = "sandbox"
    # Optional override; blank derives the mode-specific ABA PayWay host.
    ABA_PAYWAY_BASE_URL: str = ""

    # Mobile push notifications / Firebase Cloud Messaging
    FCM_ENABLED: bool = False
    FIREBASE_PROJECT_ID: str = ""
    FIREBASE_CREDENTIALS_BASE64: SecretStr = SecretStr("")

    FRONTEND_URL: str = "http://localhost:3000"
    BACKEND_URL: str = "http://localhost:8000"

    @property
    def ASYNC_DATABASE_URL(self) -> str:
        password = quote(self.POSTGRES_PASSWORD.get_secret_value(), safe="")
        user = quote(self.POSTGRES_USER, safe="")
        return (
            f"postgresql+asyncpg://{user}:{password}@{self.POSTGRES_HOST}:"
            f"{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
        )

    @property
    def SYNC_DATABASE_URL(self) -> str:
        password = quote(self.POSTGRES_PASSWORD.get_secret_value(), safe="")
        user = quote(self.POSTGRES_USER, safe="")
        return (
            f"postgresql+psycopg://{user}:{password}@{self.POSTGRES_HOST}:"
            f"{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
        )

    @property
    def REDIS_URL(self) -> str:
        password = self.REDIS_PASSWORD.get_secret_value()
        auth = f":{quote(password, safe='')}@" if password else ""
        return f"redis://{auth}{self.REDIS_HOST}:{self.REDIS_PORT}/{self.REDIS_DB}"

    @property
    def CELERY_BROKER_URL(self) -> str:
        user = quote(self.RABBITMQ_USER, safe="")
        password = quote(self.RABBITMQ_PASSWORD.get_secret_value(), safe="")
        vhost = self.RABBITMQ_VHOST
        encoded_vhost = "/" if vhost == "/" else f"/{quote(vhost.lstrip('/'), safe='')}"
        return (
            f"amqp://{user}:{password}@{self.RABBITMQ_HOST}:"
            f"{self.RABBITMQ_PORT}{encoded_vhost}"
        )

    @property
    def EFFECTIVE_CELERY_RESULT_BACKEND(self) -> str:
        return self.CELERY_RESULT_BACKEND or self.REDIS_URL.rsplit("/", 1)[0] + "/1"

    @property
    def EFFECTIVE_PAYPAL_API_BASE_URL(self) -> str:
        if self.PAYPAL_API_BASE_URL.strip():
            return self.PAYPAL_API_BASE_URL.strip().rstrip("/")
        if self.PAYPAL_MODE == "live":
            return "https://api-m.paypal.com"
        return "https://api-m.sandbox.paypal.com"

    @property
    def EFFECTIVE_ABA_PAYWAY_BASE_URL(self) -> str:
        if self.ABA_PAYWAY_BASE_URL.strip():
            return self.ABA_PAYWAY_BASE_URL.strip().rstrip("/")
        if self.ABA_PAYWAY_MODE == "live":
            return "https://checkout.payway.com.kh"
        return "https://checkout-sandbox.payway.com.kh"

    @property
    def CORS_ORIGINS(self) -> list[str]:
        return [str(origin).rstrip("/") for origin in self.BACKEND_CORS_ORIGINS]

    @property
    def EFFECTIVE_REFRESH_COOKIE_SECURE(self) -> bool:
        """Require Secure refresh cookies outside local development and tests."""
        return self.REFRESH_COOKIE_SECURE or self.APP_ENV in {"staging", "production"}

    @property
    def TRUSTED_FRONTEND_ORIGINS(self) -> list[str]:
        origins = set(self.CORS_ORIGINS)
        for value in (self.FRONTEND_URL, self.BACKEND_URL):
            if value and value.strip():
                origins.add(value.strip().rstrip("/"))
        return sorted(origins)

    @property
    def ML_ARTIFACT_PATH(self) -> Path:
        return self.ML_ARTIFACT_DIR / self.ML_ARTIFACT_FILENAME

    @model_validator(mode="after")
    def validate_environment(self) -> "Settings":
        secret = self.SECRET_KEY.get_secret_value()
        if len(secret) < 32:
            raise ValueError("SECRET_KEY must contain at least 32 characters")
        if not self.REFRESH_COOKIE_NAME.strip():
            raise ValueError("REFRESH_COOKIE_NAME must not be empty")
        if not self.REFRESH_COOKIE_PATH.startswith("/"):
            raise ValueError("REFRESH_COOKIE_PATH must start with '/'")
        for proxy in self.TRUSTED_PROXIES:
            try:
                ip_network(proxy, strict=False)
            except ValueError as exc:
                raise ValueError(
                    "TRUSTED_PROXIES entries must be IP addresses or CIDR ranges: "
                    f"{proxy!r}"
                ) from exc
        if self.EXPOSE_TRACEBACKS and self.APP_ENV in {"staging", "production"}:
            raise ValueError(
                "EXPOSE_TRACEBACKS must be disabled in staging and production"
            )
        if self.APP_ENV == "production":
            lowered = secret.lower()
            if any(
                marker in lowered
                for marker in ("change", "secret", "example", "replace", "placeholder")
            ):
                raise ValueError("Production SECRET_KEY appears to be a placeholder")
            if "*" in self.CORS_ORIGINS:
                raise ValueError("Wildcard CORS origins are not allowed in production")
            if "*" in self.ALLOWED_HOSTS:
                raise ValueError("Wildcard allowed hosts are not allowed in production")
            if self.DEBUG:
                raise ValueError("DEBUG must be disabled in production")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]


settings = get_settings()
