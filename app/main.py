"""FastAPI application — production-grade e-commerce platform."""

from __future__ import annotations

import importlib
import logging
import time
import uuid
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import BaseHTTPMiddleware

from app.core.config.paths import STATIC_DIR
from app.core.config.settings import settings
from app.core.database.session import check_database_health
from app.core.exceptions.handlers import register_exception_handlers

logging.basicConfig(
    level=getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO),
    format="%(asctime)s %(levelname)-8s %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

# ── Router registry ───────────────────────────────────────────────────────────
# Each entry: (url_prefix, module_path, router_attribute)
ROUTERS = [
    ("/auth", "app.api.auth.router", "router"),
    ("/users", "app.api.users.router", "router"),
    ("/categories", "app.api.categories.router", "router"),
    ("/products", "app.api.products.router", "router"),
    ("/inventory", "app.api.inventory.router", "router"),
    ("/cart", "app.api.cart.router", "router"),
    ("/orders", "app.api.orders.router", "router"),
    ("/payments", "app.api.payments.router", "router"),
    ("/recommendations", "app.api.recommendations.router", "router"),
    ("/analytics", "app.api.analytics.router", "router"),
    ("/chatbot", "app.api.chatbot.router", "router"),
    ("/admin", "app.api.admin.router", "router"),
    ("/vendor", "app.api.vendor.router", "router"),
]


# ── Lifespan ──────────────────────────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    logger.info("=" * 60)
    logger.info(
        "Starting %s v%s [%s]",
        settings.APP_NAME,
        settings.APP_VERSION,
        settings.APP_ENV,
    )
    logger.info("=" * 60)

    # Database — warn only, don't crash (may still be initialising)
    try:
        ok = await check_database_health()
        logger.info(
            "Database: %s", "OK" if ok else "NOT READY (will retry on requests)"
        )
    except Exception as exc:
        logger.warning("Database check failed: %s", exc)

    # Redis — fully optional
    try:
        from app.core.database.redis import get_redis

        r = await get_redis()
        await r.ping()
        logger.info("Redis: OK")
    except Exception as exc:
        logger.warning("Redis: unavailable (%s) — caching disabled", exc)

    logger.info("Application ready — listening on port 8000")
    yield

    logger.info("Shutting down...")
    try:
        from app.core.database.redis import close_redis

        await close_redis()
    except Exception:
        pass


# ── Request ID middleware ────────────────────────────────────────────────────
class RequestContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        request_id = request.headers.get("X-Request-ID", str(uuid.uuid4())[:8])
        start = time.perf_counter()
        response = await call_next(request)
        ms = (time.perf_counter() - start) * 1000
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Response-Time"] = f"{ms:.1f}ms"
        logger.debug(
            "%s %s → %d (%.1fms)",
            request.method,
            request.url.path,
            response.status_code,
            ms,
        )
        return response


# ── Application factory ──────────────────────────────────────────────────────
def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.APP_NAME,
        version=settings.APP_VERSION,
        description="AI-powered enterprise e-commerce platform API",
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )

    # ── Static files (uploaded product images) ────────────────────────────────
    # static_dir = Path("/app/static/products")
    # static_dir.mkdir(parents=True, exist_ok=True)
    # app.mount("/static", StaticFiles(directory="/app/static"), name="static")

    app.mount(
        "/static",
        StaticFiles(directory=str(STATIC_DIR)),
        name="static",
    )

    # ── Middleware ─────────────────────────────────────────────────────────────
    app.add_middleware(GZipMiddleware, minimum_size=1000)
    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],  # tighten in production via BACKEND_CORS_ORIGINS
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # ── Exception handlers ─────────────────────────────────────────────────────
    register_exception_handlers(app)

    # ── Routers (loaded defensively — one bad router won't kill the app) ───────
    prefix = settings.API_V1_PREFIX
    loaded, failed = [], []
    for route_prefix, module_path, attr in ROUTERS:
        try:
            mod = importlib.import_module(module_path)
            router = getattr(mod, attr)
            app.include_router(router, prefix=prefix)
            loaded.append(route_prefix)
        except Exception as exc:
            logger.error("FAILED to load router %s: %s", module_path, exc)
            failed.append((route_prefix, str(exc)))

    logger.info("Loaded routers: %s", ", ".join(loaded))
    if failed:
        logger.warning("Failed routers: %s", failed)

    # ── Built-in routes ────────────────────────────────────────────────────────
    @app.get("/", include_in_schema=False)
    async def root():
        return {
            "name": settings.APP_NAME,
            "version": settings.APP_VERSION,
            "environment": settings.APP_ENV,
            "docs": "/docs",
            "health": "/health",
            "api": f"{settings.API_V1_PREFIX}/...",
        }

    @app.get("/health", tags=["Infrastructure"], summary="Health check")
    async def health():
        db_ok = await check_database_health()
        return JSONResponse(
            status_code=200 if db_ok else 503,
            content={"status": "healthy" if db_ok else "degraded", "db": db_ok},
        )

    return app


app = create_app()
