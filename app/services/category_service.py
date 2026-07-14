"""Catalog-category service."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions.http import NotFoundException, ValidationException
from app.models.catalog.category import Category
from app.repositories.category_repository import CategoryRepository
from app.schemas.category import CategoryCreateRequest, CategoryUpdateRequest
from app.services.common import slugify


class CategoryService:
    """Manage category hierarchy and stable unique slugs."""

    def __init__(self, db: AsyncSession) -> None:
        self._categories = CategoryRepository(db)

    async def list_roots(
        self,
        *,
        active_only: bool = True,
        include_children: bool = True,
    ) -> list[Category]:
        return await self._categories.list_roots(
            active_only=active_only,
            include_children=include_children,
        )

    async def list_children(
        self,
        parent_id: UUID,
        *,
        active_only: bool = True,
    ) -> list[Category]:
        await self._categories.get_or_raise(parent_id)
        return await self._categories.list_children(
            parent_id,
            active_only=active_only,
        )

    async def get_by_slug(self, slug: str) -> Category:
        category = await self._categories.get_by_slug(
            slug,
            active_only=True,
            include_children=True,
        )
        if category is None:
            raise NotFoundException("Category", slug)
        return category

    async def create(self, payload: CategoryCreateRequest) -> Category:
        if payload.parent_id is not None:
            await self._categories.get_or_raise(payload.parent_id)

        slug = await self._unique_slug(payload.name)
        return await self._categories.create(
            name=payload.name.strip(),
            slug=slug,
            description=payload.description,
            image_url=payload.image_url,
            parent_id=payload.parent_id,
            is_active=payload.is_active,
            sort_order=payload.sort_order,
        )

    async def update(
        self,
        category_id: UUID,
        payload: CategoryUpdateRequest,
    ) -> Category:
        category = await self._categories.get_or_raise(category_id)
        values = payload.model_dump(exclude_unset=True)
        if not values:
            raise ValidationException("At least one category field must be provided")

        if "parent_id" in values:
            await self._validate_parent(category_id, values["parent_id"])

        if "name" in values:
            values["name"] = values["name"].strip()
            values["slug"] = await self._unique_slug(
                values["name"],
                exclude_id=category_id,
            )

        return await self._categories.update(category, values)

    async def deactivate(self, category_id: UUID) -> Category:
        category = await self._categories.get_or_raise(category_id)
        return await self._categories.update(category, is_active=False)

    async def _unique_slug(
        self,
        name: str,
        *,
        exclude_id: UUID | None = None,
    ) -> str:
        base = slugify(name) or "category"
        candidate = base
        counter = 2
        while await self._categories.slug_exists(
            candidate,
            exclude_id=exclude_id,
        ):
            candidate = f"{base}-{counter}"
            counter += 1
        return candidate

    async def _validate_parent(
        self,
        category_id: UUID,
        parent_id: UUID | None,
    ) -> None:
        if parent_id is None:
            return
        if parent_id == category_id:
            raise ValidationException("A category cannot be its own parent")

        current_id: UUID | None = parent_id
        visited: set[UUID] = set()
        while current_id is not None:
            if current_id in visited:
                raise ValidationException("Category hierarchy contains a cycle")
            visited.add(current_id)

            parent = await self._categories.get_by_id(current_id)
            if parent is None:
                raise NotFoundException("Category", current_id)
            if parent.id == category_id:
                raise ValidationException(
                    "A category cannot be moved below one of its descendants"
                )
            current_id = parent.parent_id
