"""FastAPI application factory for the Smart E-Commerce Platform."""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.api import api_router
from app.core.config.paths import STATIC_DIR
from app.core.config.settings import settings
from app.core.database.redis import close_redis
from app.core.database.session import close_database
from app.core.exceptions.handlers import register_exception_handlers
from app.core.health import collect_health, readiness_ok
from app.core.middleware import RateLimitMiddleware, SecurityHeadersMiddleware
from app.utils.logging import (
    bind_request_context,
    clear_request_context,
    setup_logging,
)

setup_logging()
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    logger.info(
        "Starting %s v%s [%s]",
        settings.APP_NAME,
        settings.APP_VERSION,
        settings.APP_ENV,
    )
    services = await collect_health()
    app.state.startup_health = services
    for service, result in services.items():
        log = logger.info if result["status"] == "ok" else logger.warning
        log("Startup dependency %s: %s", service, result["status"])

    yield

    logger.info("Shutting down application")
    await close_redis()
    await close_database()


class RequestContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex
        request.state.request_id = request_id
        bind_request_context(request_id, request.method, request.url.path)
        started = time.perf_counter()
        try:
            response = await call_next(request)
        finally:
            elapsed_ms = (time.perf_counter() - started) * 1000
            clear_request_context()

        response.headers["X-Request-ID"] = request_id
        response.headers["X-Response-Time"] = f"{elapsed_ms:.1f}ms"
        return response


def create_app() -> FastAPI:
    docs_enabled = settings.DOCS_ENABLED or settings.APP_ENV != "production"
    app = FastAPI(
        title=settings.APP_NAME,
        version=settings.APP_VERSION,
        description="AI-powered e-commerce platform API",
        docs_url="/docs" if docs_enabled else None,
        redoc_url="/redoc" if docs_enabled else None,
        openapi_url="/openapi.json" if docs_enabled else None,
        lifespan=lifespan,
    )

    STATIC_DIR.mkdir(parents=True, exist_ok=True)
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    app.add_middleware(GZipMiddleware, minimum_size=1000)
    if settings.ENABLE_SECURITY_HEADERS:
        app.add_middleware(SecurityHeadersMiddleware)
    if settings.ENABLE_RATE_LIMITING:
        app.add_middleware(
            RateLimitMiddleware,
            max_requests=settings.RATE_LIMIT_REQUESTS,
            window_seconds=settings.RATE_LIMIT_PERIOD,
            trusted_proxies=settings.TRUSTED_PROXIES,
        )
    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=settings.ALLOWED_HOSTS or ["*"],
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "X-Request-ID",
            "X-Chatbot-Token",
        ],
        expose_headers=["X-Request-ID", "X-Response-Time"],
    )

    register_exception_handlers(app)
    app.include_router(api_router, prefix=settings.API_V1_PREFIX)

    @app.get("/", include_in_schema=False)
    async def root() -> dict[str, str]:
        return {
            "name": settings.APP_NAME,
            "version": settings.APP_VERSION,
            "environment": settings.APP_ENV,
            "health": "/health",
            "api": settings.API_V1_PREFIX,
        }

    @app.get("/health/live", tags=["Infrastructure"])
    async def liveness() -> dict[str, str]:
        return {"status": "alive"}

    @app.get("/health/ready", tags=["Infrastructure"])
    async def readiness() -> JSONResponse:
        services = await collect_health()
        ready = readiness_ok(services)
        return JSONResponse(
            status_code=200 if ready else 503,
            content={
                "status": "ready" if ready else "not_ready",
                "services": services,
            },
        )

    @app.get("/health", tags=["Infrastructure"])
    async def health() -> JSONResponse:
        services = await collect_health()
        ready = readiness_ok(services)
        return JSONResponse(
            status_code=200 if ready else 503,
            content={
                "status": "healthy" if ready else "degraded",
                "services": services,
            },
        )

    return app


app = create_app()
