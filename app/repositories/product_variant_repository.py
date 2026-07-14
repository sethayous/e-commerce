"""Product-variant persistence queries."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.catalog.product_variant import ProductVariant
from app.repositories.base import BaseRepository


class ProductVariantRepository(BaseRepository[ProductVariant]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(ProductVariant, db)

    async def get_by_sku(self, sku: str) -> ProductVariant | None:
        result = await self._db.execute(
            select(ProductVariant)
            .where(ProductVariant.sku == sku.strip())
            .options(
                selectinload(ProductVariant.product),
                selectinload(ProductVariant.inventory),
            )
        )
        return result.scalar_one_or_none()

    async def get_with_inventory(
        self,
        variant_id: UUID,
        *,
        for_update: bool = False,
    ) -> ProductVariant | None:
        stmt = (
            select(ProductVariant)
            .where(ProductVariant.id == variant_id)
            .options(
                selectinload(ProductVariant.product),
                selectinload(ProductVariant.inventory),
            )
        )
        if for_update:
            stmt = stmt.with_for_update()

        result = await self._db.execute(stmt)
        return result.scalar_one_or_none()

    async def list_for_product(
        self,
        product_id: UUID,
        *,
        active_only: bool = False,
    ) -> list[ProductVariant]:
        filters = [ProductVariant.product_id == product_id]
        if active_only:
            filters.append(ProductVariant.is_active.is_(True))

        return await self.get_all(
            filters=filters,
            order_by=ProductVariant.created_at.asc(),
            options=[selectinload(ProductVariant.inventory)],
            limit=1000,
        )

    async def sku_exists(
        self,
        sku: str,
        *,
        exclude_id: UUID | None = None,
    ) -> bool:
        filters = [ProductVariant.sku == sku.strip()]
        if exclude_id is not None:
            filters.append(ProductVariant.id != exclude_id)
        return await self.exists(filters)
