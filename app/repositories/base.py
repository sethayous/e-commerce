"""Reusable async repository primitives.

Repositories in this package only build and execute database operations. They
flush changes but never commit or roll back; transaction ownership belongs to
the caller.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, Generic, TypeVar, TypedDict
from uuid import UUID

from sqlalchemy import exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.interfaces import ORMOption
from sqlalchemy.sql.elements import ColumnElement

from app.core.database.session import Base

ModelT = TypeVar("ModelT", bound=Base)


class PageResult(TypedDict, Generic[ModelT]):
    """Typed pagination payload used by repository list queries."""

    items: list[ModelT]
    total: int
    page: int
    page_size: int
    pages: int


class BaseRepository(Generic[ModelT]):
    """Generic async CRUD repository for SQLAlchemy models with UUID keys."""

    def __init__(self, model: type[ModelT], db: AsyncSession) -> None:
        self._model = model
        self._db = db

    @property
    def model(self) -> type[ModelT]:
        return self._model

    @property
    def db(self) -> AsyncSession:
        return self._db

    async def get_by_id(
        self,
        record_id: UUID,
        *,
        options: Sequence[ORMOption] | None = None,
        for_update: bool = False,
    ) -> ModelT | None:
        stmt = select(self._model).where(getattr(self._model, "id") == record_id)
        if options:
            stmt = stmt.options(*options)
        if for_update:
            stmt = stmt.with_for_update()

        result = await self._db.execute(stmt)
        return result.unique().scalar_one_or_none()

    async def get_or_raise(
        self,
        record_id: UUID,
        *,
        options: Sequence[ORMOption] | None = None,
        for_update: bool = False,
    ) -> ModelT:
        """Return a record or raise the project's existing not-found error."""

        from app.core.exceptions.http import NotFoundException

        instance = await self.get_by_id(
            record_id,
            options=options,
            for_update=for_update,
        )
        if instance is None:
            raise NotFoundException(self._model.__name__, record_id)
        return instance

    async def first(
        self,
        *,
        filters: Sequence[ColumnElement[bool]] | None = None,
        order_by: Any | None = None,
        options: Sequence[ORMOption] | None = None,
        for_update: bool = False,
    ) -> ModelT | None:
        stmt = select(self._model)
        if filters:
            stmt = stmt.where(*filters)
        if options:
            stmt = stmt.options(*options)
        if order_by is not None:
            if isinstance(order_by, (list, tuple)):
                stmt = stmt.order_by(*order_by)
            else:
                stmt = stmt.order_by(order_by)
        if for_update:
            stmt = stmt.with_for_update()

        result = await self._db.execute(stmt.limit(1))
        return result.unique().scalar_one_or_none()

    async def get_all(
        self,
        *,
        offset: int = 0,
        limit: int = 20,
        filters: Sequence[ColumnElement[bool]] | None = None,
        order_by: Any | None = None,
        options: Sequence[ORMOption] | None = None,
    ) -> list[ModelT]:
        if offset < 0:
            raise ValueError("offset must be greater than or equal to zero")
        if limit < 1:
            raise ValueError("limit must be greater than zero")

        stmt = select(self._model)
        if filters:
            stmt = stmt.where(*filters)
        if options:
            stmt = stmt.options(*options)
        if order_by is not None:
            if isinstance(order_by, (list, tuple)):
                stmt = stmt.order_by(*order_by)
            else:
                stmt = stmt.order_by(order_by)

        result = await self._db.execute(stmt.offset(offset).limit(limit))
        return list(result.unique().scalars().all())

    async def count(
        self,
        filters: Sequence[ColumnElement[bool]] | None = None,
    ) -> int:
        stmt = select(func.count()).select_from(self._model)
        if filters:
            stmt = stmt.where(*filters)

        result = await self._db.execute(stmt)
        return int(result.scalar_one())

    async def exists(
        self,
        filters: Sequence[ColumnElement[bool]],
    ) -> bool:
        stmt = select(exists().where(*filters))
        result = await self._db.execute(stmt)
        return bool(result.scalar_one())

    async def add(self, instance: ModelT, *, refresh: bool = False) -> ModelT:
        self._db.add(instance)
        await self._db.flush()
        if refresh:
            await self._db.refresh(instance)
        return instance

    async def create(self, *, refresh: bool = True, **values: Any) -> ModelT:
        instance = self._model(**values)
        return await self.add(instance, refresh=refresh)

    async def update(
        self,
        instance: ModelT,
        values: Mapping[str, Any] | None = None,
        *,
        refresh: bool = True,
        **kwargs: Any,
    ) -> ModelT:
        changes = dict(values or {})
        changes.update(kwargs)

        for field, value in changes.items():
            if not hasattr(self._model, field):
                raise AttributeError(
                    f"{self._model.__name__} has no mapped attribute {field!r}"
                )
            setattr(instance, field, value)

        self._db.add(instance)
        await self._db.flush()
        if refresh:
            await self._db.refresh(instance)
        return instance

    async def delete(self, instance: ModelT) -> None:
        await self._db.delete(instance)
        await self._db.flush()

    async def delete_by_id(self, record_id: UUID) -> bool:
        instance = await self.get_by_id(record_id)
        if instance is None:
            return False
        await self.delete(instance)
        return True

    async def bulk_create(
        self,
        items: Sequence[Mapping[str, Any]],
    ) -> list[ModelT]:
        instances = [self._model(**dict(item)) for item in items]
        self._db.add_all(instances)
        await self._db.flush()
        return instances

    async def paginate(
        self,
        *,
        page: int = 1,
        page_size: int = 20,
        filters: Sequence[ColumnElement[bool]] | None = None,
        order_by: Any | None = None,
        options: Sequence[ORMOption] | None = None,
    ) -> PageResult[ModelT]:
        if page < 1:
            raise ValueError("page must be greater than or equal to one")
        if page_size < 1:
            raise ValueError("page_size must be greater than zero")

        total = await self.count(filters)
        items = await self.get_all(
            offset=(page - 1) * page_size,
            limit=page_size,
            filters=filters,
            order_by=order_by,
            options=options,
        )

        return {
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "pages": (total + page_size - 1) // page_size,
        }
