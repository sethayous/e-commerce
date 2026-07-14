"""Product-image persistence queries."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.catalog.product_image import ProductImage
from app.repositories.base import BaseRepository


class ProductImageRepository(BaseRepository[ProductImage]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(ProductImage, db)

    async def list_for_product(self, product_id: UUID) -> list[ProductImage]:
        result = await self._db.execute(
            select(ProductImage)
            .where(ProductImage.product_id == product_id)
            .order_by(ProductImage.sort_order.asc(), ProductImage.id.asc())
        )
        return list(result.scalars().all())

    async def get_primary(self, product_id: UUID) -> ProductImage | None:
        result = await self._db.execute(
            select(ProductImage).where(
                ProductImage.product_id == product_id,
                ProductImage.is_primary.is_(True),
            )
        )
        return result.scalar_one_or_none()

    async def clear_primary(
        self,
        product_id: UUID,
        *,
        exclude_image_id: UUID | None = None,
    ) -> None:
        stmt = update(ProductImage).where(
            ProductImage.product_id == product_id,
            ProductImage.is_primary.is_(True),
        )
        if exclude_image_id is not None:
            stmt = stmt.where(ProductImage.id != exclude_image_id)

        await self._db.execute(stmt.values(is_primary=False))
        await self._db.flush()
