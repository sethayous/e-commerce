"""Customer wishlist application service."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions.http import NotFoundException
from app.models.catalog.wishlist_item import WishlistItem
from app.repositories.base import PageResult
from app.repositories.product_repository import ProductRepository
from app.repositories.wishlist_repository import WishlistRepository


class WishlistService:
    def __init__(self, db: AsyncSession) -> None:
        self._products = ProductRepository(db)
        self._wishlist = WishlistRepository(db)

    async def list_items(
        self,
        user_id: UUID,
        *,
        page: int = 1,
        page_size: int = 24,
    ) -> PageResult[WishlistItem]:
        return await self._wishlist.list_for_user(
            user_id,
            page=page,
            page_size=page_size,
        )

    async def list_product_ids(self, user_id: UUID) -> list[UUID]:
        return await self._wishlist.list_product_ids(user_id)

    async def add(self, user_id: UUID, product_id: UUID) -> WishlistItem:
        product = await self._products.get_with_details(
            product_id,
            active_only=True,
            include_reviews=False,
        )
        if product is None:
            raise NotFoundException("Product", product_id)

        existing = await self._wishlist.get_for_user_product(user_id, product_id)
        if existing is not None:
            return existing

        await self._wishlist.add(
            WishlistItem(user_id=user_id, product_id=product_id),
            refresh=False,
        )
        created = await self._wishlist.get_for_user_product(user_id, product_id)
        if created is None:  # Defensive guard for an unexpected persistence failure.
            raise NotFoundException("Wishlist item", product_id)
        return created

    async def remove(self, user_id: UUID, product_id: UUID) -> None:
        item = await self._wishlist.get_for_user_product(
            user_id,
            product_id,
            with_product=False,
        )
        if item is not None:
            await self._wishlist.delete(item)
