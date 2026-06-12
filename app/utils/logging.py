"""
Logging configuration.

Sets up structlog for structured JSON logging in production
and pretty console output in development.

Usage:
    from app.utils.logging import setup_logging, get_logger
    setup_logging()
    logger = get_logger(__name__)
    logger.info("User logged in", user_id=str(user.id), email=user.email)
"""

from __future__ import annotations

import logging
import logging.config
import sys
from typing import Any

import structlog

from app.core.config.settings import settings


def setup_logging() -> None:
    """
    Configure structlog + stdlib logging.
    Called once at application startup in lifespan().
    """
    log_level = getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO)

    # ── Shared processors (always applied) ───────────────────────────────────
    shared_processors: list[Any] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.stdlib.PositionalArgumentsFormatter(),
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
    ]

    if settings.LOG_FORMAT == "json" or settings.APP_ENV == "production":
        # ── JSON output (production) ──────────────────────────────────────────
        renderer = structlog.processors.JSONRenderer()
        structlog.configure(
            processors=shared_processors
            + [
                structlog.processors.dict_tracebacks,
                renderer,
            ],
            wrapper_class=structlog.make_filtering_bound_logger(log_level),
            context_class=dict,
            logger_factory=structlog.PrintLoggerFactory(sys.stdout),
            cache_logger_on_first_use=True,
        )
    else:
        # ── Pretty console output (development) ───────────────────────────────
        structlog.configure(
            processors=shared_processors
            + [
                structlog.dev.ConsoleRenderer(colors=True),
            ],
            wrapper_class=structlog.make_filtering_bound_logger(log_level),
            context_class=dict,
            logger_factory=structlog.PrintLoggerFactory(sys.stderr),
            cache_logger_on_first_use=True,
        )

    # ── Configure stdlib logging to route through structlog ───────────────────
    logging.config.dictConfig(
        {
            "version": 1,
            "disable_existing_loggers": False,
            "handlers": {
                "default": {
                    "class": "logging.StreamHandler",
                    "stream": "ext://sys.stdout",
                    "formatter": "structlog",
                }
            },
            "formatters": {
                "structlog": {
                    "()": structlog.stdlib.ProcessorFormatter,
                    "processors": [
                        structlog.stdlib.ProcessorFormatter.remove_processors_meta,
                        structlog.dev.ConsoleRenderer()
                        if settings.LOG_FORMAT != "json"
                        else structlog.processors.JSONRenderer(),
                    ],
                    "foreign_pre_chain": shared_processors,
                }
            },
            "root": {"level": settings.LOG_LEVEL.upper(), "handlers": ["default"]},
            "loggers": {
                # Suppress noisy third-party loggers
                "uvicorn.access": {"level": "WARNING"},
                "sqlalchemy.engine": {
                    "level": "WARNING" if not settings.DEBUG else "INFO"
                },
                "httpx": {"level": "WARNING"},
                "httpcore": {"level": "WARNING"},
                "celery": {"level": "INFO"},
                "elasticsearch": {"level": "WARNING"},
            },
        }
    )


def get_logger(name: str) -> structlog.BoundLogger:
    """
    Get a named structlog logger.

    Preferred over logging.getLogger() for new code.
    Provides type-safe, structured key=value logging.

    Example:
        logger = get_logger(__name__)
        logger.info("Processing order", order_id=str(order.id), total=str(order.total))
    """
    return structlog.get_logger(name)


def bind_request_context(
    request_id: str,
    method: str,
    path: str,
    user_id: str | None = None,
) -> None:
    """
    Bind per-request context variables so they appear in all log lines
    within a request. Call from RequestContextMiddleware.
    """
    structlog.contextvars.bind_contextvars(
        request_id=request_id,
        method=method,
        path=path,
        **({"user_id": user_id} if user_id else {}),
    )


def clear_request_context() -> None:
    """Clear per-request context. Call after the request completes."""
    structlog.contextvars.clear_contextvars()
