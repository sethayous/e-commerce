"""Wishlist persistence queries."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.catalog.product import Product
from app.models.catalog.wishlist_item import WishlistItem
from app.repositories.base import BaseRepository, PageResult


_WISHLIST_OPTIONS = (
    selectinload(WishlistItem.product).selectinload(Product.images),
    selectinload(WishlistItem.product).selectinload(Product.vendor),
)


class WishlistRepository(BaseRepository[WishlistItem]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(WishlistItem, db)

    async def get_for_user_product(
        self,
        user_id: UUID,
        product_id: UUID,
        *,
        with_product: bool = True,
    ) -> WishlistItem | None:
        stmt = select(WishlistItem).where(
            WishlistItem.user_id == user_id,
            WishlistItem.product_id == product_id,
        )
        if with_product:
            stmt = stmt.options(*_WISHLIST_OPTIONS)
        result = await self._db.execute(stmt)
        return result.unique().scalar_one_or_none()

    async def list_for_user(
        self,
        user_id: UUID,
        *,
        page: int = 1,
        page_size: int = 24,
    ) -> PageResult[WishlistItem]:
        return await self.paginate(
            page=page,
            page_size=page_size,
            filters=[WishlistItem.user_id == user_id],
            order_by=WishlistItem.created_at.desc(),
            options=list(_WISHLIST_OPTIONS),
        )

    async def list_product_ids(self, user_id: UUID) -> list[UUID]:
        result = await self._db.execute(
            select(WishlistItem.product_id)
            .where(WishlistItem.user_id == user_id)
            .order_by(WishlistItem.created_at.desc())
        )
        return list(result.scalars().all())
