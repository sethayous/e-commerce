"""Category persistence queries."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.catalog.category import Category
from app.repositories.base import BaseRepository


class CategoryRepository(BaseRepository[Category]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(Category, db)

    async def get_by_slug(
        self,
        slug: str,
        *,
        active_only: bool = True,
        include_children: bool = False,
    ) -> Category | None:
        stmt = select(Category).where(Category.slug == slug.strip().lower())
        if active_only:
            stmt = stmt.where(Category.is_active.is_(True))
        if include_children:
            stmt = stmt.options(selectinload(Category.children))

        result = await self._db.execute(stmt)
        return result.unique().scalar_one_or_none()

    async def slug_exists(
        self,
        slug: str,
        *,
        exclude_id: UUID | None = None,
    ) -> bool:
        filters = [Category.slug == slug.strip().lower()]
        if exclude_id is not None:
            filters.append(Category.id != exclude_id)
        return await self.exists(filters)

    async def list_roots(
        self,
        *,
        active_only: bool = True,
        include_children: bool = True,
    ) -> list[Category]:
        stmt = select(Category).where(Category.parent_id.is_(None))
        if active_only:
            stmt = stmt.where(Category.is_active.is_(True))
        if include_children:
            stmt = stmt.options(selectinload(Category.children))

        result = await self._db.execute(
            stmt.order_by(Category.sort_order.asc(), Category.name.asc())
        )
        return list(result.unique().scalars().all())

    async def list_children(
        self,
        parent_id: UUID,
        *,
        active_only: bool = True,
    ) -> list[Category]:
        filters = [Category.parent_id == parent_id]
        if active_only:
            filters.append(Category.is_active.is_(True))

        return await self.get_all(
            filters=filters,
            order_by=(Category.sort_order.asc(), Category.name.asc()),
            limit=1000,
        )
