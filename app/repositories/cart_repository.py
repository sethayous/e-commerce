"""Cart aggregate persistence queries."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, cast
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from sqlalchemy.orm.interfaces import ORMOption

from app.models.cart.cart import Cart
from app.models.cart.cart_item import CartItem
from app.models.catalog.product import Product
from app.models.catalog.product_variant import ProductVariant
from app.repositories.base import BaseRepository


def _cart_options() -> list[ORMOption]:
    return [
        selectinload(Cart.coupon),
        selectinload(Cart.items)
        .selectinload(CartItem.variant)
        .selectinload(ProductVariant.product)
        .selectinload(Product.images),
        selectinload(Cart.items)
        .selectinload(CartItem.variant)
        .selectinload(ProductVariant.inventory),
    ]


class CartRepository(BaseRepository[Cart]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(Cart, db)

    async def get_by_user_id(
        self,
        user_id: UUID,
        *,
        with_items: bool = True,
        for_update: bool = False,
    ) -> Cart | None:
        stmt = select(Cart).where(Cart.user_id == user_id)
        if with_items:
            stmt = stmt.options(*_cart_options())
        if for_update:
            stmt = stmt.with_for_update()

        result = await self._db.execute(stmt)
        return result.unique().scalar_one_or_none()

    async def get_by_session_id(
        self,
        session_id: str,
        *,
        with_items: bool = True,
        for_update: bool = False,
    ) -> Cart | None:
        stmt = select(Cart).where(Cart.session_id == session_id.strip())
        if with_items:
            stmt = stmt.options(*_cart_options())
        if for_update:
            stmt = stmt.with_for_update()

        result = await self._db.execute(stmt)
        return result.unique().scalar_one_or_none()

    async def get_with_items(
        self,
        cart_id: UUID,
        *,
        for_update: bool = False,
    ) -> Cart | None:
        return await self.get_by_id(
            cart_id,
            options=_cart_options(),
            for_update=for_update,
        )

    async def get_item(
        self,
        cart_id: UUID,
        variant_id: UUID,
        *,
        for_update: bool = False,
    ) -> CartItem | None:
        stmt = (
            select(CartItem)
            .where(
                CartItem.cart_id == cart_id,
                CartItem.variant_id == variant_id,
            )
            .options(
                selectinload(CartItem.variant)
                .selectinload(ProductVariant.product)
                .selectinload(Product.images),
                selectinload(CartItem.variant).selectinload(ProductVariant.inventory),
            )
        )
        if for_update:
            stmt = stmt.with_for_update()

        result = await self._db.execute(stmt)
        return result.scalar_one_or_none()

    async def add_item(self, item: CartItem) -> CartItem:
        self._db.add(item)
        await self._db.flush()
        return item

    async def remove_item(self, item: CartItem) -> None:
        await self._db.delete(item)
        await self._db.flush()

    async def clear_items(self, cart: Cart) -> int:
        """Remove every item from a loaded cart through its ORM relationship.

        A bulk DELETE leaves ``cart.items`` containing instances that SQLAlchemy
        has marked as deleted. Re-adding or updating that Cart then cascades over
        those deleted children and raises ``InvalidRequestError``. Clearing the
        loaded relationship lets the configured delete-orphan cascade keep the
        database and the in-memory aggregate in sync.
        """
        if "items" not in cart.__dict__:
            await self._db.refresh(cart, attribute_names=["items"])

        removed_count = len(cart.items)
        cart.items.clear()
        await self._db.flush()
        return removed_count

    async def delete_expired(self, *, now: datetime | None = None) -> int:
        current_time = now or datetime.now(timezone.utc)
        result = await self._db.execute(
            delete(Cart).where(
                Cart.expires_at.is_not(None),
                Cart.expires_at <= current_time,
            )
        )
        await self._db.flush()
        return int(cast(CursorResult[Any], result).rowcount or 0)
