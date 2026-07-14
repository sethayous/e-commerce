"""Cart aggregate service.

All cart lines are keyed by ``variant_id``. Product identity and inventory are
resolved through the variant relationship.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions.http import (
    InsufficientStockException,
    NotFoundException,
    ValidationException,
)
from app.models.cart.cart import Cart
from app.models.cart.cart_item import CartItem
from app.models.catalog.product_variant import ProductVariant
from app.repositories.cart_repository import CartRepository
from app.repositories.product_variant_repository import ProductVariantRepository
from app.schemas.cart import CartItemRequest
from app.services.coupon_service import CouponService
from app.services.inventory_service import InventoryService
from app.services.product_variant_service import ProductVariantService


class CartService:
    """Create carts, merge guest carts, and validate variant-level stock."""

    def __init__(self, db: AsyncSession) -> None:
        self._carts = CartRepository(db)
        self._variants = ProductVariantRepository(db)
        self._inventory = InventoryService(db)
        self._coupons = CouponService(db)

    async def get_or_create_cart(self, user_id: UUID) -> Cart:
        cart = await self._carts.get_by_user_id(user_id, with_items=True)
        if cart is not None:
            return cart
        return await self._carts.create(user_id=user_id)

    async def get_or_create_guest_cart(
        self,
        session_id: str,
        *,
        expires_in_days: int = 30,
    ) -> Cart:
        normalized = session_id.strip()
        if not normalized:
            raise ValidationException("session_id cannot be empty")
        if len(normalized) > 255:
            raise ValidationException("session_id cannot exceed 255 characters")
        if not 1 <= expires_in_days <= 365:
            raise ValidationException("expires_in_days must be between 1 and 365")

        cart = await self._carts.get_by_session_id(normalized, with_items=True)
        if cart is not None:
            return cart
        return await self._carts.create(
            session_id=normalized,
            expires_at=datetime.now(UTC) + timedelta(days=expires_in_days),
        )

    async def get_guest_cart(self, session_id: str) -> Cart | None:
        return await self._carts.get_by_session_id(
            session_id,
            with_items=True,
        )

    async def get_cart(self, user_id: UUID) -> Cart:
        return await self.get_or_create_cart(user_id)

    async def merge_guest_cart(self, user_id: UUID, session_id: str) -> Cart:
        normalized = session_id.strip()
        if not normalized:
            raise ValidationException("session_id cannot be empty")
        guest_cart = await self._carts.get_by_session_id(
            normalized,
            with_items=True,
            for_update=True,
        )
        user_cart = await self._carts.get_by_user_id(
            user_id,
            with_items=True,
            for_update=True,
        )
        if user_cart is None:
            user_cart = await self._carts.create(user_id=user_id)

        if guest_cart is None or guest_cart.id == user_cart.id:
            return user_cart

        existing_by_variant = {item.variant_id: item for item in user_cart.items}
        for guest_item in list(guest_cart.items):
            variant = guest_item.variant
            inventory = variant.inventory
            available = (
                self._inventory.available_quantity(inventory)
                if inventory is not None
                else 0
            )
            if available <= 0 or not variant.is_active or not variant.product.is_active:
                continue

            target_quantity = min(100, guest_item.quantity)
            existing = existing_by_variant.get(guest_item.variant_id)
            if existing is not None:
                target_quantity = min(
                    100,
                    existing.quantity + guest_item.quantity,
                )
                if target_quantity > available:
                    target_quantity = available
                existing.quantity = target_quantity
                existing.unit_price = self._effective_price(variant)
                await self._carts.add_item(existing)
            else:
                target_quantity = min(target_quantity, available)
                new_item = CartItem(
                    cart_id=user_cart.id,
                    variant_id=guest_item.variant_id,
                    quantity=target_quantity,
                    unit_price=self._effective_price(variant),
                )
                await self._carts.add_item(new_item)
                existing_by_variant[guest_item.variant_id] = new_item

        await self._carts.delete(guest_cart)
        refreshed = await self._carts.get_with_items(user_cart.id)
        return refreshed or user_cart

    async def add_item(
        self,
        user_id: UUID,
        payload: CartItemRequest,
    ) -> CartItem:
        cart = await self._carts.get_by_user_id(
            user_id,
            with_items=True,
            for_update=True,
        )
        if cart is None:
            cart = await self._carts.create(user_id=user_id)

        variant = await self._get_sellable_variant(payload.variant_id)
        available = self._available(variant)
        existing = await self._carts.get_item(
            cart.id,
            payload.variant_id,
            for_update=True,
        )
        target_quantity = payload.quantity + (existing.quantity if existing else 0)
        if target_quantity > 100:
            raise ValidationException("Cart item quantity cannot exceed 100")
        if available < target_quantity:
            raise InsufficientStockException(variant.product.name, max(available, 0))

        unit_price = self._effective_price(variant)
        if existing is not None:
            existing.quantity = target_quantity
            existing.unit_price = unit_price
            return await self._carts.add_item(existing)

        return await self._carts.add_item(
            CartItem(
                cart_id=cart.id,
                variant_id=variant.id,
                quantity=payload.quantity,
                unit_price=unit_price,
            )
        )

    async def remove_item(self, user_id: UUID, item_id: UUID) -> None:
        cart = await self._carts.get_by_user_id(
            user_id,
            with_items=True,
            for_update=True,
        )
        if cart is None:
            raise NotFoundException("Cart item", item_id)

        item = next((entry for entry in cart.items if entry.id == item_id), None)
        if item is None:
            raise NotFoundException("Cart item", item_id)
        await self._carts.remove_item(item)

    async def update_item_quantity(
        self,
        user_id: UUID,
        item_id: UUID,
        quantity: int,
    ) -> CartItem:
        cart = await self._carts.get_by_user_id(
            user_id,
            with_items=True,
            for_update=True,
        )
        if cart is None:
            raise NotFoundException("Cart item", item_id)

        item = next((entry for entry in cart.items if entry.id == item_id), None)
        if item is None:
            raise NotFoundException("Cart item", item_id)
        if quantity <= 0:
            await self._carts.remove_item(item)
            return item
        if quantity > 100:
            raise ValidationException("Cart item quantity cannot exceed 100")

        variant = await self._get_sellable_variant(item.variant_id)
        available = self._available(variant)
        if available < quantity:
            raise InsufficientStockException(variant.product.name, max(available, 0))

        item.quantity = quantity
        item.unit_price = self._effective_price(variant)
        return await self._carts.add_item(item)

    async def apply_coupon(self, user_id: UUID, code: str) -> Cart:
        cart = await self._carts.get_by_user_id(
            user_id,
            with_items=True,
            for_update=True,
        )
        if cart is None:
            cart = await self._carts.create(user_id=user_id)

        subtotal = sum(
            (item.unit_price * item.quantity for item in cart.items),
            start=Decimal("0.00"),
        )
        coupon = await self._coupons.get_valid_coupon(
            code,
            subtotal=subtotal,
        )
        return await self._carts.update(
            cart,
            coupon_id=coupon.id,
            refresh=False,
        )

    async def remove_coupon(self, user_id: UUID) -> Cart:
        cart = await self._carts.get_by_user_id(
            user_id,
            with_items=True,
            for_update=True,
        )
        if cart is None:
            raise NotFoundException("Cart", user_id)
        return await self._carts.update(
            cart,
            coupon_id=None,
            refresh=False,
        )

    async def clear(self, user_id: UUID) -> Cart:
        cart = await self._carts.get_by_user_id(
            user_id,
            with_items=True,
            for_update=True,
        )
        if cart is None:
            return await self.get_or_create_cart(user_id)
        await self._carts.clear_items(cart.id)
        await self._carts.update(
            cart,
            coupon_id=None,
            refresh=False,
        )
        refreshed = await self._carts.get_with_items(cart.id)
        return refreshed or cart

    async def _get_sellable_variant(self, variant_id: UUID) -> ProductVariant:
        variant = await self._variants.get_with_inventory(variant_id)
        if (
            variant is None
            or not variant.is_active
            or not variant.product.is_active
        ):
            raise NotFoundException("ProductVariant", variant_id)
        if variant.inventory is None:
            raise InsufficientStockException(variant.product.name, 0)
        return variant

    def _available(self, variant: ProductVariant) -> int:
        if variant.inventory is None:
            return 0
        return self._inventory.available_quantity(variant.inventory)

    @staticmethod
    def _effective_price(variant: ProductVariant) -> Decimal:
        return ProductVariantService.effective_price(variant)


__all__ = ["CartService", "CouponService"]
