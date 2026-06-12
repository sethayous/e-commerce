"""
Async database engine, session factory, and base model.

Uses SQLAlchemy 2.0 async patterns with asyncpg driver.
All database operations should go through the get_db() dependency.
"""

from collections.abc import AsyncGenerator
from typing import Any

from sqlalchemy import MetaData, text
from sqlalchemy.ext.asyncio import (
    AsyncAttrs,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.core.config.settings import settings

# ── Naming convention for constraints (Alembic-friendly) ─────────────────────
POSTGRES_NAMING_CONVENTION: dict[str, str] = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

# ── Async engine ──────────────────────────────────────────────────────────────
engine = create_async_engine(
    settings.ASYNC_DATABASE_URL,
    echo=settings.DEBUG,
    pool_pre_ping=True,  # detect stale connections
    pool_size=10,  # base pool size
    max_overflow=20,  # allow burst to 30 total connections
    pool_timeout=30,  # wait up to 30s for a connection
    pool_recycle=1800,  # recycle connections every 30 min
    connect_args={
        "server_settings": {
            "application_name": settings.APP_NAME,
            "jit": "off",  # disable JIT for OLTP workloads
        }
    },
)

# ── Session factory ───────────────────────────────────────────────────────────
AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,  # avoid lazy-loading issues after commit
    autocommit=False,
    autoflush=False,
)


# ── Declarative base ──────────────────────────────────────────────────────────
class Base(AsyncAttrs, DeclarativeBase):
    """
    All ORM models inherit from this base.
    AsyncAttrs enables awaiting lazy-loaded relationships.
    """

    metadata = MetaData(naming_convention=POSTGRES_NAMING_CONVENTION)

    def to_dict(self) -> dict[str, Any]:
        """Serialize model to a plain dict (excludes private/SA internals)."""
        return {col.name: getattr(self, col.name) for col in self.__table__.columns}


# ── FastAPI dependency ────────────────────────────────────────────────────────
async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """
    Yields an async database session for the duration of a request.
    Commits on success, rolls back on exception, always closes the session.

    Usage:
        @router.get("/")
        async def endpoint(db: AsyncSession = Depends(get_db)):
            ...
    """
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


# ── Health check helper ────────────────────────────────────────────────────────
async def check_database_health() -> bool:
    """Ping the database. Used by /health endpoint."""
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False
