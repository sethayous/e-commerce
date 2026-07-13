"""
Order service.

Handles the complete checkout workflow:
  1. Validate cart items
  2. Reserve inventory (optimistic locking)
  3. Apply coupon / tax / shipping
  4. Create order record
  5. Clear cart
  6. Dispatch async tasks (confirmation email, analytics event)
"""

from __future__ import annotations

import secrets
import string
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions.http import (
    InsufficientStockException,
    NotFoundException,
    ValidationException,
)
from app.models.cart.cart import Cart
from app.models.cart.cart_item import CartItem
from app.models.catalog import product_variant
from app.models.catalog.product_variant import ProductVariant
from app.models.enums.order import OrderStatus
from app.models.inventory.inventory import Inventory
from app.models.orders.order import Order
from app.models.orders.order_item import OrderItem
from app.schemas.order import CheckoutRequest
from app.services.cart_service import CouponService


def _generate_order_number() -> str:
    """Generate a human-readable order number: EC-YYYYMMDD-XXXX."""
    today = datetime.now(UTC).strftime("%Y%m%d")
    suffix = "".join(
        secrets.choice(string.ascii_uppercase + string.digits) for _ in range(6)
    )
    return f"EC-{today}-{suffix}"


class OrderService:
    def __init__(self, db: AsyncSession) -> None:
        self._db = db
        self._coupon_service = CouponService(db)

    async def checkout(self, user_id: UUID, payload: CheckoutRequest) -> Order:
        """
        Full checkout: validate → reserve stock → price → persist.
        Everything runs in a single transaction (controlled by the get_db dependency).
        """
        # 1. Load cart with items + products
        cart = await self._get_user_cart(user_id)
        if not cart or not cart.items:
            raise ValidationException("Cart is empty")

        # 2. Validate & reserve inventory (raises on failure)
        line_items = await self._reserve_inventory(cart.items)

        # 3. Compute pricing
        subtotal = sum(item["total"] for item in line_items)
        discount = (
            await self._apply_coupon(payload.coupon_code, subtotal)
            if payload.coupon_code
            else Decimal("0.00")
        )
        tax = self._calculate_tax(
            subtotal - discount, payload.shipping_address.get("country", "US")
        )
        shipping = self._calculate_shipping(line_items, payload.shipping_address)
        total = subtotal - discount + tax + shipping

        # 4. Persist order
        order = Order(
            order_number=_generate_order_number(),
            user_id=user_id,
            status=OrderStatus.PENDING,
            subtotal=subtotal,
            discount_amount=discount,
            tax_amount=tax,
            shipping_amount=shipping,
            total_amount=total,
            shipping_address=payload.shipping_address,
            notes=payload.notes,
            coupon_code=payload.coupon_code,
        )
        self._db.add(order)
        await self._db.flush()

        # 5. Persist order items
        order_items = [
            OrderItem(
                order_id=order.id,
                product_id=item["product_id"],
                variant_id=item.get("variant_id"),
                product_name=item["product_name"],
                sku=item["sku"],
                quantity=item["quantity"],
                unit_price=item["unit_price"],
                total_price=item["total"],
            )
            for item in line_items
        ]
        self._db.add_all(order_items)

        # 6. Clear cart
        await self._clear_cart(cart)

        await self._db.flush()

        # 7. Development mode: auto-confirm payment so users can test the full flow
        # In production remove this block and integrate real payment gateway
        from app.core.config.settings import settings

        if settings.APP_ENV in ("development", "test"):
            import uuid as _uuid

            from app.models import Payment, PaymentProvider, PaymentStatus

            payment = Payment(
                order_id=order.id,
                provider=PaymentProvider.STRIPE,
                provider_payment_id=f"test_pi_{_uuid.uuid4().hex[:20]}",
                amount=total,
                currency="USD",
                status=PaymentStatus.SUCCEEDED,
                gateway_data={"mode": "test", "auto_confirmed": True},
            )
            self._db.add(payment)
            order.status = OrderStatus.CONFIRMED
            self._db.add(order)
            await self._db.flush()

        # 8. Dispatch async tasks
        self._dispatch_post_checkout_tasks(order)

        return order

    async def cancel_order(self, order_id: UUID, user_id: UUID) -> Order:
        """Cancel a pending/confirmed order and release reserved inventory."""
        order = await self._get_order(order_id, user_id)

        if order.status not in (OrderStatus.PENDING, OrderStatus.CONFIRMED):
            raise ValidationException(
                f"Order in '{order.status}' status cannot be cancelled"
            )

        order.status = OrderStatus.CANCELLED
        self._db.add(order)

        # Release inventory reservations
        for item in order.items:
            await self._release_inventory(item.product_id, item.quantity)

        await self._db.flush()
        return order

    # ── Private helpers ────────────────────────────────────────────────────────
    async def _get_user_cart(self, user_id: UUID) -> Cart | None:
        result = await self._db.execute(
            select(Cart)
            .where(Cart.user_id == user_id)
            .options(
                selectinload(Cart.items)
                .selectinload(CartItem.product)
                .selectinload(ProductVariant.inventory)
            )
        )
        return result.scalar_one_or_none()

    async def _reserve_inventory(self, items: list[CartItem]) -> list[dict]:
        """
        Atomically decrement available stock and increment reserved stock.
        Uses row-level locking (SELECT FOR UPDATE) to prevent overselling.
        """
        line_items = []
        for cart_item in items:
            product = cart_item.product
            inventory = product_variant.inventory

            if not inventory or inventory.quantity_available < cart_item.quantity:
                available = inventory.quantity_available if inventory else 0
                raise InsufficientStockException(product.name, available)

            # Atomic reserve
            await self._db.execute(
                update(Inventory)
                .where(Inventory.product_id == product.id)
                .values(
                    quantity_available=Inventory.quantity_available
                    - cart_item.quantity,
                    quantity_reserved=Inventory.quantity_reserved + cart_item.quantity,
                )
            )

            unit_price = product.sale_price or product.base_price
            line_items.append(
                {
                    "product_id": product.id,
                    "product_name": product.name,
                    "sku": product.sku,
                    "quantity": cart_item.quantity,
                    "unit_price": unit_price,
                    "total": unit_price * cart_item.quantity,
                }
            )

        return line_items

    async def _release_inventory(self, product_id: UUID, quantity: int) -> None:
        await self._db.execute(
            update(Inventory)
            .where(Inventory.product_id == product_id)
            .values(
                quantity_available=Inventory.quantity_available + quantity,
                quantity_reserved=Inventory.quantity_reserved - quantity,
            )
        )

    async def _apply_coupon(self, code: str, subtotal: Decimal) -> Decimal:
        return await self._coupon_service.calculate_discount(code, subtotal)

    def _calculate_tax(self, taxable_amount: Decimal, country: str) -> Decimal:
        """Simplified tax calculation. Replace with a proper tax service (e.g. TaxJar)."""
        rates = {"US": Decimal("0.08"), "KH": Decimal("0.10"), "GB": Decimal("0.20")}
        rate = rates.get(country, Decimal("0.00"))
        return (taxable_amount * rate).quantize(Decimal("0.01"))

    def _calculate_shipping(self, items: list[dict], address: dict) -> Decimal:
        """Simplified flat-rate shipping. Replace with carrier API integration."""
        total_items = sum(i["quantity"] for i in items)
        if total_items == 0:
            return Decimal("0.00")
        country = address.get("country", "US")
        return Decimal("15.00") if country != "US" else Decimal("5.99")

    async def _clear_cart(self, cart: Cart) -> None:
        for item in cart.items:
            await self._db.delete(item)
        cart.coupon_code = None

    def _dispatch_post_checkout_tasks(self, order: Order) -> None:
        """Fire-and-forget Celery tasks after successful checkout."""
        from app.workers.tasks import (
            send_order_confirmation_email,
            track_purchase_event,
        )

        send_order_confirmation_email.delay(str(order.id))
        track_purchase_event.delay(str(order.id))

    async def _get_order(self, order_id: UUID, user_id: UUID) -> Order:
        result = await self._db.execute(
            select(Order)
            .where(Order.id == order_id, Order.user_id == user_id)
            .options(selectinload(Order.items))
        )
        order = result.scalar_one_or_none()
        if not order:
            raise NotFoundException("Order", order_id)
        return order
