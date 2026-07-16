"""Order and checkout orchestration."""

from __future__ import annotations

import secrets
import string
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions.http import NotFoundException, ValidationException
from app.models.cart.cart_item import CartItem
from app.models.enums.order import OrderStatus
from app.models.enums.payment import PaymentProvider, PaymentStatus
from app.models.orders.order import Order
from app.models.orders.order_item import OrderItem
from app.repositories.base import PageResult
from app.repositories.cart_repository import CartRepository
from app.repositories.coupon_repository import CouponRepository
from app.repositories.order_repository import OrderRepository
from app.repositories.payment_repository import PaymentRepository
from app.schemas.order import CheckoutRequest
from app.services.common import money
from app.services.coupon_service import CouponService
from app.services.inventory_service import InventoryService
from app.services.product_variant_service import ProductVariantService


class OrderService:
    """Reserve stock, snapshot order lines, and transition order inventory."""

    def __init__(self, db: AsyncSession) -> None:
        self._orders = OrderRepository(db)
        self._carts = CartRepository(db)
        self._coupon_repo = CouponRepository(db)
        self._payments = PaymentRepository(db)
        self._coupons = CouponService(db)
        self._inventory = InventoryService(db)

    async def checkout(
        self,
        user_id: UUID,
        payload: CheckoutRequest,
    ) -> Order:
        cart = await self._carts.get_by_user_id(
            user_id,
            with_items=True,
            for_update=True,
        )
        if cart is None or not cart.items:
            raise ValidationException("Cart is empty")

        line_items = await self._reserve_and_price(cart.items)
        subtotal = money(
            sum(
                (item["total_price"] for item in line_items),
                start=Decimal("0.00"),
            )
        )

        coupon = None
        requested_code = payload.coupon_code.strip() if payload.coupon_code else None
        if requested_code:
            coupon = await self._coupons.get_valid_coupon(
                requested_code,
                subtotal=subtotal,
                for_update=True,
            )
        elif cart.coupon is not None:
            coupon = await self._coupons.get_valid_coupon(
                cart.coupon.code,
                subtotal=subtotal,
                for_update=True,
            )

        discount = (
            self._coupons.calculate_coupon_discount(coupon, subtotal)
            if coupon is not None
            else Decimal("0.00")
        )
        taxable = max(subtotal - discount, Decimal("0.00"))
        country = payload.shipping_address.get("country", "")
        tax = self._calculate_tax(taxable, country)
        shipping = self._calculate_shipping(line_items, payload.shipping_address)
        total = money(taxable + tax + shipping)

        order_items = [
            OrderItem(
                product_id=item["product_id"],
                variant_id=item["variant_id"],
                product_name=item["product_name"],
                variant_name=item["variant_name"],
                sku=item["sku"],
                quantity=item["quantity"],
                unit_price=item["unit_price"],
                total_price=item["total_price"],
            )
            for item in line_items
        ]

        # Persist the order and its item snapshots as one ORM aggregate.
        # Assigning ``order.items`` after the order has already been flushed can
        # make SQLAlchemy lazy-load the existing collection. In an AsyncSession,
        # that implicit I/O raises MissingGreenlet.
        order = await self._orders.create(
            order_number=await self._new_order_number(),
            user_id=user_id,
            status=OrderStatus.PENDING,
            subtotal=subtotal,
            coupon_id=coupon.id if coupon else None,
            coupon_code=coupon.code if coupon else None,
            discount_amount=discount,
            tax_amount=tax,
            shipping_amount=shipping,
            total_amount=total,
            shipping_address=dict(payload.shipping_address),
            notes=payload.notes,
            items=order_items,
            refresh=False,
        )

        if coupon is not None:
            consumed = await self._coupon_repo.increment_usage(coupon.id)
            if not consumed:
                raise ValidationException(
                    f"Coupon code '{coupon.code}' became unavailable during checkout"
                )

        await self._carts.clear_items(cart)
        await self._carts.update(
            cart,
            coupon_id=None,
            refresh=False,
        )

        detailed = await self._orders.get_with_details(order.id)
        return detailed or order

    async def get_order(
        self,
        order_id: UUID,
        *,
        user_id: UUID | None = None,
    ) -> Order:
        order = (
            await self._orders.get_for_user(order_id, user_id)
            if user_id is not None
            else await self._orders.get_with_details(order_id)
        )
        if order is None:
            raise NotFoundException("Order", order_id)
        return order

    async def list_user_orders(
        self,
        user_id: UUID,
        *,
        page: int = 1,
        page_size: int = 10,
        status: OrderStatus | None = None,
    ) -> PageResult[Order]:
        return await self._orders.get_user_orders(
            user_id,
            page=page,
            page_size=page_size,
            status_filter=status,
        )

    async def confirm_order(
        self,
        order_id: UUID,
        *,
        performed_by: UUID | None = None,
    ) -> Order:
        order = await self._orders.get_with_details(
            order_id,
            for_update=True,
        )
        if order is None:
            raise NotFoundException("Order", order_id)
        if order.status == OrderStatus.CONFIRMED:
            return order
        if order.status != OrderStatus.PENDING:
            raise ValidationException(
                f"Order in '{order.status}' status cannot be confirmed"
            )

        for item in sorted(order.items, key=lambda entry: str(entry.variant_id)):
            if item.variant_id is None:
                raise ValidationException(
                    f"Order item {item.id} is missing its variant reference"
                )
            await self._inventory.consume_reservation(
                item.variant_id,
                item.quantity,
                reference=order.order_number,
                performed_by=performed_by,
            )

        return await self._orders.update(
            order,
            status=OrderStatus.CONFIRMED,
            refresh=False,
        )

    async def cancel_order(
        self,
        order_id: UUID,
        user_id: UUID | None = None,
        *,
        performed_by: UUID | None = None,
    ) -> Order:
        order = await self._orders.get_with_details(
            order_id,
            for_update=True,
        )
        if order is None or (user_id is not None and order.user_id != user_id):
            raise NotFoundException("Order", order_id)
        if order.status not in {
            OrderStatus.PENDING,
            OrderStatus.CONFIRMED,
        }:
            raise ValidationException(
                f"Order in '{order.status}' status cannot be cancelled"
            )
        if (
            order.status == OrderStatus.CONFIRMED
            and order.payment is not None
            and order.payment.status
            in {
                PaymentStatus.SUCCEEDED,
                PaymentStatus.PARTIALLY_REFUNDED,
            }
        ):
            raise ValidationException(
                "Paid orders must be refunded through the payment flow"
            )

        for item in sorted(order.items, key=lambda entry: str(entry.variant_id)):
            if item.variant_id is None:
                continue
            if order.status == OrderStatus.PENDING:
                await self._inventory.release_reservation(
                    item.variant_id,
                    item.quantity,
                )
            else:
                await self._inventory.restore_cancelled_order(
                    item.variant_id,
                    item.quantity,
                    reference=order.order_number,
                    performed_by=performed_by,
                )

        if order.coupon_id is not None:
            coupon = await self._coupon_repo.get_by_id(
                order.coupon_id,
                for_update=True,
            )
            if coupon is not None and coupon.current_uses > 0:
                await self._coupon_repo.update(
                    coupon,
                    current_uses=coupon.current_uses - 1,
                    refresh=False,
                )

        return await self._orders.update(
            order,
            status=OrderStatus.CANCELLED,
            refresh=False,
        )

    async def set_status(
        self,
        order_id: UUID,
        status: OrderStatus,
    ) -> Order:
        order = await self._orders.get_with_details(
            order_id,
            for_update=True,
        )
        if order is None:
            raise NotFoundException("Order", order_id)

        allowed = {
            OrderStatus.CONFIRMED: {OrderStatus.PROCESSING},
            OrderStatus.PROCESSING: {OrderStatus.SHIPPED},
            OrderStatus.SHIPPED: {OrderStatus.DELIVERED},
        }
        if status not in allowed.get(order.status, set()):
            raise ValidationException(
                f"Cannot transition order from '{order.status}' to '{status}'"
            )

        updated_order = await self._orders.update(
            order,
            status=status,
            refresh=False,
        )

        # A Cash on Delivery payment remains pending while the parcel is in
        # transit. Delivery confirms that the vendor collected the cash.
        if (
            status == OrderStatus.DELIVERED
            and order.payment is not None
            and order.payment.provider == PaymentProvider.COD
            and order.payment.status == PaymentStatus.PENDING
        ):
            await self._payments.update(
                order.payment,
                status=PaymentStatus.SUCCEEDED,
                gateway_data={
                    **dict(order.payment.gateway_data or {}),
                    "cash_collected": True,
                },
                refresh=False,
            )

        return updated_order

    async def _reserve_and_price(
        self,
        cart_items: list[CartItem],
    ) -> list[dict]:
        lines: list[dict] = []
        for cart_item in sorted(
            cart_items,
            key=lambda entry: str(entry.variant_id),
        ):
            variant = cart_item.variant
            if (
                variant is None
                or not variant.is_active
                or not variant.product.is_active
            ):
                raise ValidationException(
                    f"Variant {cart_item.variant_id} is no longer available"
                )

            await self._inventory.reserve(
                cart_item.variant_id,
                cart_item.quantity,
            )
            unit_price = ProductVariantService.effective_price(variant)
            cart_item.unit_price = unit_price
            await self._carts.add_item(cart_item)

            lines.append(
                {
                    "product_id": variant.product_id,
                    "variant_id": variant.id,
                    "product_name": variant.product.name,
                    "variant_name": variant.name,
                    "sku": variant.sku,
                    "quantity": cart_item.quantity,
                    "unit_price": money(unit_price),
                    "total_price": money(unit_price * cart_item.quantity),
                }
            )
        return lines

    async def _new_order_number(self) -> str:
        date_part = datetime.now(UTC).strftime("%Y%m%d")
        alphabet = string.ascii_uppercase + string.digits
        for _ in range(10):
            suffix = "".join(secrets.choice(alphabet) for _ in range(6))
            candidate = f"EC-{date_part}-{suffix}"
            if not await self._orders.order_number_exists(candidate):
                return candidate
        raise ValidationException("Could not generate a unique order number")

    @staticmethod
    def _calculate_tax(
        taxable_amount: Decimal,
        country: str,
    ) -> Decimal:
        rates = {
            "US": Decimal("0.08"),
            "KH": Decimal("0.10"),
            "GB": Decimal("0.20"),
        }
        rate = rates.get(country.strip().upper(), Decimal("0.00"))
        return money(taxable_amount * rate)

    @staticmethod
    def _calculate_shipping(
        items: list[dict],
        address: dict,
    ) -> Decimal:
        if not items:
            return Decimal("0.00")
        country = str(address.get("country", "")).strip().upper()
        return Decimal("5.99") if country == "US" else Decimal("15.00")
