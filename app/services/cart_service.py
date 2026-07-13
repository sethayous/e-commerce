"""
Cart service — cart lifecycle, guest cart merging, coupon application.
Coupon service — validate and calculate discount codes.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions.http import NotFoundException, ValidationException
from app.models.cart.cart import Cart
from app.models.cart.cart_item import CartItem
from app.models.catalog import product_variant
from app.models.catalog.product import Product
from app.models.catalog.product_variant import ProductVariant
from app.models.marketing.coupon import Coupon
from app.schemas.cart import CartItemRequest

# ══════════════════════════════════════════════════════════════════════════════
# Cart Service
# ══════════════════════════════════════════════════════════════════════════════


class CartService:
    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def get_or_create_cart(self, user_id: UUID) -> Cart:
        """Return the user's cart, creating one if it doesn't exist."""
        result = await self._db.execute(
            select(Cart)
            .where(Cart.user_id == user_id)
            .options(selectinload(Cart.items))
        )
        cart = result.scalar_one_or_none()
        if not cart:
            cart = Cart(user_id=user_id)
            self._db.add(cart)
            await self._db.flush()
            await self._db.refresh(cart)
        return cart

    async def get_guest_cart(self, session_id: str) -> Cart | None:
        result = await self._db.execute(
            select(Cart)
            .where(Cart.session_id == session_id)
            .options(selectinload(Cart.items))
        )
        return result.scalar_one_or_none()

    async def merge_guest_cart(self, user_id: UUID, session_id: str) -> Cart:
        """
        Merge a guest cart into the authenticated user's cart.
        Called after login. Guest cart is deleted after merging.
        """
        guest_cart = await self.get_guest_cart(session_id)
        if not guest_cart or not guest_cart.items:
            return await self.get_or_create_cart(user_id)

        user_cart = await self.get_or_create_cart(user_id)

        # Map existing user cart items by product
        existing = {item.product_id: item for item in user_cart.items}

        for guest_item in guest_cart.items:
            if guest_item.product_id in existing:
                # Merge quantities
                existing[guest_item.product_id].quantity += guest_item.quantity
                self._db.add(existing[guest_item.product_id])
            else:
                new_item = CartItem(
                    cart_id=user_cart.id,
                    product_id=guest_item.product_id,
                    variant_id=guest_item.variant_id,
                    quantity=guest_item.quantity,
                    unit_price=guest_item.unit_price,
                )
                self._db.add(new_item)

        # Delete guest cart
        await self._db.delete(guest_cart)
        await self._db.flush()
        await self._db.refresh(user_cart)
        return user_cart

    async def add_item(self, user_id: UUID, payload: CartItemRequest) -> CartItem:
        cart = await self.get_or_create_cart(user_id)

        # Validate product exists and is in stock
        prod_result = await self._db.execute(
            select(Product)
            .where(Product.id == payload.product_id, Product.is_active)
            .options(selectinload(ProductVariant.inventory))
        )
        product = prod_result.scalar_one_or_none()
        if not product:
            raise NotFoundException("Product", payload.product_id)

        inventory = product_variant.inventory
        available = inventory.quantity_available if inventory else 0
        if available < payload.quantity:
            from app.core.exceptions.http import InsufficientStockException

            raise InsufficientStockException(product.name, available)

        # Upsert: if product already in cart, increment quantity
        item_result = await self._db.execute(
            select(CartItem).where(
                CartItem.cart_id == cart.id,
                CartItem.product_id == payload.product_id,
                CartItem.variant_id == payload.variant_id,
            )
        )
        existing_item = item_result.scalar_one_or_none()

        unit_price = product.sale_price or product.base_price

        if existing_item:
            existing_item.quantity = min(existing_item.quantity + payload.quantity, 99)
            existing_item.unit_price = unit_price  # refresh price
            self._db.add(existing_item)
            await self._db.flush()
            return existing_item

        item = CartItem(
            cart_id=cart.id,
            product_id=payload.product_id,
            variant_id=payload.variant_id,
            quantity=payload.quantity,
            unit_price=unit_price,
        )
        self._db.add(item)
        await self._db.flush()
        return item

    async def remove_item(self, user_id: UUID, item_id: UUID) -> None:
        result = await self._db.execute(
            select(CartItem)
            .join(Cart)
            .where(CartItem.id == item_id, Cart.user_id == user_id)
        )
        item = result.scalar_one_or_none()
        if not item:
            raise NotFoundException("Cart item", item_id)
        await self._db.delete(item)
        await self._db.flush()

    async def update_item_quantity(
        self, user_id: UUID, item_id: UUID, quantity: int
    ) -> CartItem:
        result = await self._db.execute(
            select(CartItem)
            .join(Cart)
            .where(CartItem.id == item_id, Cart.user_id == user_id)
        )
        item = result.scalar_one_or_none()
        if not item:
            raise NotFoundException("Cart item", item_id)
        if quantity <= 0:
            await self._db.delete(item)
            await self._db.flush()
            return item
        item.quantity = min(quantity, 99)
        self._db.add(item)
        await self._db.flush()
        return item

    async def apply_coupon(self, user_id: UUID, code: str) -> Cart:
        cart = await self.get_or_create_cart(user_id)
        # Validate coupon exists (full validation happens at checkout)
        coupon_svc = CouponService(self._db)
        await coupon_svc.get_valid_coupon(code)
        cart.coupon_code = code.upper()
        self._db.add(cart)
        await self._db.flush()
        return cart


# ══════════════════════════════════════════════════════════════════════════════
# Coupon Service
# ══════════════════════════════════════════════════════════════════════════════


class CouponService:
    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def get_valid_coupon(self, code: str) -> Coupon:
        """Fetch and validate a coupon by code."""
        result = await self._db.execute(
            select(Coupon).where(Coupon.code == code.upper(), Coupon.is_active)
        )
        coupon = result.scalar_one_or_none()

        if not coupon:
            raise ValidationException(f"Coupon code '{code}' is invalid or expired")

        if coupon.expires_at and coupon.expires_at < datetime.now(UTC):
            raise ValidationException(f"Coupon code '{code}' has expired")

        if coupon.max_uses is not None and coupon.current_uses >= coupon.max_uses:
            raise ValidationException(
                f"Coupon code '{code}' has reached its usage limit"
            )

        return coupon

    async def calculate_discount(self, code: str, subtotal: Decimal) -> Decimal:
        """
        Validate coupon and calculate the discount amount.
        Returns Decimal("0.00") if coupon is invalid (silent fail for checkout flow).
        """
        try:
            coupon = await self.get_valid_coupon(code)
        except ValidationException:
            return Decimal("0.00")

        if subtotal < coupon.minimum_order_amount:
            raise ValidationException(
                f"Order minimum for this coupon is ${coupon.minimum_order_amount:.2f}. "
                f"Your subtotal is ${subtotal:.2f}."
            )

        if coupon.discount_type == "percentage":
            discount = (subtotal * coupon.discount_value / 100).quantize(
                Decimal("0.01")
            )
        else:  # fixed
            discount = min(coupon.discount_value, subtotal)

        return discount

    async def increment_usage(self, code: str) -> None:
        """Increment usage count after successful checkout. Called by OrderService."""
        from sqlalchemy import update

        await self._db.execute(
            update(Coupon)
            .where(Coupon.code == code.upper())
            .values(current_uses=Coupon.current_uses + 1)
        )
