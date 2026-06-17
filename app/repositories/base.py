"""
Generic async repository base.

Provides type-safe CRUD operations for all SQLAlchemy models.
Domain repositories extend this class and add query methods specific
to their aggregate.

Pattern: Repository abstracts all database access.
         Services call repositories; routes call services.
"""

from __future__ import annotations

from typing import Any, Generic, TypeVar
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database.session import Base

ModelT = TypeVar("ModelT", bound=Base)


class BaseRepository(Generic[ModelT]):
    """
    Generic async CRUD repository.

    Usage:
        class UserRepository(BaseRepository[User]):
            def __init__(self, db: AsyncSession):
                super().__init__(User, db)
    """

    def __init__(self, model: type[ModelT], db: AsyncSession) -> None:
        self._model = model
        self._db = db

    # ── Read ──────────────────────────────────────────────────────────────────
    async def get_by_id(self, id: UUID) -> ModelT | None:
        result = await self._db.execute(select(self._model).where(self._model.id == id))
        return result.scalar_one_or_none()

    async def get_or_raise(self, id: UUID) -> ModelT:
        """Raise NotFoundException if the record doesn't exist."""
        from app.core.exceptions.http import NotFoundException

        instance = await self.get_by_id(id)
        if instance is None:
            raise NotFoundException(self._model.__name__, id)
        return instance

    async def get_all(
        self,
        *,
        offset=0,
        limit=20,
        filters: list[Any] | None = None,
        order_by: Any | None = None,
        options: list[Any] | None = None,
    ) -> list[ModelT]:
        stmt = select(self._model)

        if filters:
            stmt = stmt.where(*filters)

        if options:
            stmt = stmt.options(*options)

        if order_by is not None:
            stmt = stmt.order_by(order_by)

        stmt = stmt.offset(offset).limit(limit)

        result = await self._db.execute(stmt)
        return list(result.scalars().all())

    async def count(self, filters: list[Any] | None = None) -> int:
        stmt = select(func.count()).select_from(self._model)
        if filters:
            stmt = stmt.where(*filters)
        result = await self._db.execute(stmt)
        return result.scalar_one()

    # ── Write ─────────────────────────────────────────────────────────────────
    async def create(self, **kwargs: Any) -> ModelT:
        instance = self._model(**kwargs)
        self._db.add(instance)
        await self._db.flush()  # get the auto-generated ID without committing
        await self._db.refresh(instance)
        return instance

    async def update(self, instance: ModelT, **kwargs: Any) -> ModelT:
        for key, value in kwargs.items():
            setattr(instance, key, value)
        self._db.add(instance)
        await self._db.flush()
        await self._db.refresh(instance)
        return instance

    async def delete(self, instance: ModelT) -> None:
        await self._db.delete(instance)
        await self._db.flush()

    async def bulk_create(self, items: list[dict[str, Any]]) -> list[ModelT]:
        instances = [self._model(**item) for item in items]
        self._db.add_all(instances)
        await self._db.flush()
        return instances

    # ── Pagination helper ─────────────────────────────────────────────────────
    async def paginate(
        self,
        *,
        page: int = 1,
        page_size: int = 20,
        filters: list[Any] | None = None,
        order_by: Any | None = None,
        options: list[Any] | None = None,
    ) -> dict[str, Any]:
        """Returns {'items': [...], 'total': N, 'page': N, 'pages': N}."""
        offset = (page - 1) * page_size
        total = await self.count(filters)
        items = await self.get_all(
            offset=offset, limit=page_size, filters=filters, order_by=order_by, options=options,
        )
        return {
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "pages": (total + page_size - 1) // page_size,
        }
