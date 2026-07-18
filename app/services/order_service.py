"""Order and checkout orchestration."""

from __future__ import annotations

import secrets
import string
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions.http import (
    NotFoundException,
    PaymentException,
    ValidationException,
)
from app.models.cart.cart_item import CartItem
from app.models.enums.order import OrderStatus
from app.models.enums.payment import PaymentProvider, PaymentStatus
from app.models.orders.order import Order
from app.models.orders.order_fulfillment import OrderFulfillment
from app.models.orders.order_item import OrderItem
from app.repositories.base import PageResult
from app.repositories.cart_repository import CartRepository
from app.repositories.coupon_repository import CouponRepository
from app.repositories.order_fulfillment_repository import OrderFulfillmentRepository
from app.repositories.order_repository import OrderRepository
from app.repositories.payment_repository import PaymentRepository
from app.schemas.order import CheckoutRequest
from app.services.common import money
from app.services.coupon_service import CouponService
from app.services.inventory_service import InventoryService
from app.services.product_variant_service import ProductVariantService


class OrderService:
    """Reserve stock, snapshot order lines, and manage vendor fulfillments."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db
        self._orders = OrderRepository(db)
        self._fulfillments = OrderFulfillmentRepository(db)
        self._carts = CartRepository(db)
        self._coupon_repo = CouponRepository(db)
        self._payments = PaymentRepository(db)
        self._coupons = CouponService(db)
        self._inventory = InventoryService(db)

    async def checkout(self, user_id: UUID, payload: CheckoutRequest) -> Order:
        cart = await self._carts.get_by_user_id(
            user_id, with_items=True, for_update=True
        )
        if cart is None or not cart.items:
            raise ValidationException("Cart is empty")

        line_items = await self._reserve_and_price(cart.items)
        subtotal = money(
            sum((item["total_price"] for item in line_items), Decimal("0.00"))
        )

        coupon = None
        requested_code = payload.coupon_code.strip() if payload.coupon_code else None
        if requested_code:
            coupon = await self._coupons.get_valid_coupon(
                requested_code, subtotal=subtotal, for_update=True
            )
        elif cart.coupon is not None:
            coupon = await self._coupons.get_valid_coupon(
                cart.coupon.code, subtotal=subtotal, for_update=True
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

        vendor_subtotals: dict[UUID, Decimal] = {}
        for item in line_items:
            vendor_id = item["vendor_id"]
            vendor_subtotals[vendor_id] = money(
                vendor_subtotals.get(vendor_id, Decimal("0.00")) + item["total_price"]
            )
        discount_shares = self._allocate_amount(discount, vendor_subtotals)
        tax_shares = self._allocate_amount(tax, vendor_subtotals)
        shipping_shares = self._allocate_amount(shipping, vendor_subtotals)

        order = Order(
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
        )

        fulfillment_by_vendor: dict[UUID, OrderFulfillment] = {}
        for vendor_id, vendor_subtotal in vendor_subtotals.items():
            vendor_total = money(
                vendor_subtotal
                - discount_shares[vendor_id]
                + tax_shares[vendor_id]
                + shipping_shares[vendor_id]
            )
            fulfillment_by_vendor[vendor_id] = OrderFulfillment(
                order=order,
                vendor_id=vendor_id,
                status=OrderStatus.PENDING,
                payment_status=PaymentStatus.PENDING,
                subtotal=vendor_subtotal,
                shipping_amount=shipping_shares[vendor_id],
                total_amount=vendor_total,
            )

        for item in line_items:
            fulfillment = fulfillment_by_vendor[item["vendor_id"]]
            OrderItem(
                order=order,
                fulfillment=fulfillment,
                vendor_id=item["vendor_id"],
                product_id=item["product_id"],
                variant_id=item["variant_id"],
                product_name=item["product_name"],
                variant_name=item["variant_name"],
                sku=item["sku"],
                quantity=item["quantity"],
                unit_price=item["unit_price"],
                total_price=item["total_price"],
            )

        await self._orders.add(order, refresh=False)

        if coupon is not None:
            consumed = await self._coupon_repo.increment_usage(coupon.id)
            if not consumed:
                raise ValidationException(
                    f"Coupon code '{coupon.code}' became unavailable during checkout"
                )

        await self._carts.clear_items(cart)
        await self._carts.update(cart, coupon_id=None, refresh=False)

        detailed = await self._orders.get_with_details(order.id)
        return detailed or order

    async def get_order(self, order_id: UUID, *, user_id: UUID | None = None) -> Order:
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
            user_id, page=page, page_size=page_size, status_filter=status
        )

    async def confirm_order(
        self, order_id: UUID, *, performed_by: UUID | None = None
    ) -> Order:
        order = await self._orders.get_with_details(order_id, for_update=True)
        if order is None:
            raise NotFoundException("Order", order_id)
        if order.status not in {OrderStatus.PENDING, OrderStatus.CONFIRMED}:
            raise ValidationException(
                f"Order in '{order.status}' status cannot be confirmed"
            )

        if order.status == OrderStatus.PENDING:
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

        paid = (
            order.payment is not None
            and order.payment.status == PaymentStatus.SUCCEEDED
        )
        confirmed_at = datetime.now(UTC) if paid else None
        for fulfillment in order.fulfillments:
            if fulfillment.status == OrderStatus.PENDING:
                fulfillment.status = OrderStatus.CONFIRMED
            if paid:
                fulfillment.payment_status = PaymentStatus.SUCCEEDED
                fulfillment.payment_confirmed_at = confirmed_at
            self._db.add(fulfillment)

        order.status = OrderStatus.CONFIRMED
        self._db.add(order)
        await self._db.flush()
        return await self.get_order(order.id)

    async def mark_aba_payments_submitted(self, order_id: UUID, user_id: UUID) -> Order:
        """Record the customer's claim that all vendor KHQR payments were sent."""
        order = await self._orders.get_with_details(order_id, for_update=True)
        if order is None or order.user_id != user_id:
            raise NotFoundException("Order", order_id)
        if (
            order.payment is None
            or order.payment.provider != PaymentProvider.ABA_PAYWAY
        ):
            raise PaymentException("This order is not using ABA KHQR payment")
        if order.status in {OrderStatus.CANCELLED, OrderStatus.REFUNDED}:
            raise ValidationException(
                f"Payment cannot be submitted for an order in '{order.status}' status"
            )

        submitted_at = datetime.now(UTC)
        for fulfillment in order.fulfillments:
            if fulfillment.payment_submitted_at is None:
                fulfillment.payment_submitted_at = submitted_at
                self._db.add(fulfillment)

        gateway_data = dict(order.payment.gateway_data or {})
        gateway_data["customer_marked_paid_at"] = submitted_at.isoformat()
        order.payment.gateway_data = gateway_data
        self._db.add(order.payment)
        await self._db.flush()
        return await self.get_order(order.id, user_id=user_id)

    async def confirm_vendor_aba_payment(
        self, vendor_id: UUID, order_id: UUID
    ) -> OrderFulfillment:
        fulfillments = await self._fulfillments.list_for_vendor_order(
            vendor_id, order_id, for_update=True
        )
        if not fulfillments:
            raise NotFoundException("Vendor fulfillment", order_id)

        fulfillment = fulfillments[0]
        order = fulfillment.order
        if (
            order.payment is None
            or order.payment.provider != PaymentProvider.ABA_PAYWAY
        ):
            raise PaymentException("This order is not using vendor ABA KHQR payment")
        if all(
            entry.payment_status == PaymentStatus.SUCCEEDED for entry in fulfillments
        ):
            return fulfillment
        invalid = next(
            (
                entry
                for entry in fulfillments
                if entry.payment_status != PaymentStatus.SUCCEEDED
                and entry.status != OrderStatus.PENDING
            ),
            None,
        )
        if invalid is not None:
            raise ValidationException(
                f"Payment cannot be confirmed while fulfillment is '{invalid.status}'"
            )

        unique_items = {item.id: item for entry in fulfillments for item in entry.items}
        items = sorted(
            unique_items.values(),
            key=lambda entry: str(entry.variant_id),
        )
        for item in items:
            if item.variant_id is None:
                raise ValidationException(
                    f"Order item {item.id} is missing its variant reference"
                )
            await self._inventory.consume_reservation(
                item.variant_id,
                item.quantity,
                reference=f"{order.order_number}:{vendor_id}",
                performed_by=vendor_id,
            )

        confirmed_at = datetime.now(UTC)
        for entry in fulfillments:
            entry.payment_status = PaymentStatus.SUCCEEDED
            entry.payment_submitted_at = entry.payment_submitted_at or confirmed_at
            entry.payment_confirmed_at = confirmed_at
            entry.status = OrderStatus.CONFIRMED
            self._db.add(entry)

        gateway_data = dict(order.payment.gateway_data or {})
        confirmed_vendors = set(gateway_data.get("confirmed_vendor_ids", []))
        confirmed_vendors.add(str(vendor_id))
        gateway_data["confirmed_vendor_ids"] = sorted(confirmed_vendors)
        order.payment.gateway_data = gateway_data
        self._db.add(order.payment)
        await self._sync_parent_order(order.id)
        await self._sync_parent_payment(order.id)
        await self._db.flush()
        refreshed = await self._fulfillments.get_for_vendor_order(vendor_id, order_id)
        return refreshed or fulfillment

    async def cancel_order(
        self,
        order_id: UUID,
        user_id: UUID | None = None,
        *,
        performed_by: UUID | None = None,
    ) -> Order:
        order = await self._orders.get_with_details(order_id, for_update=True)
        if order is None or (user_id is not None and order.user_id != user_id):
            raise NotFoundException("Order", order_id)
        if order.status == OrderStatus.CANCELLED:
            return order
        if any(
            fulfillment.status
            not in {OrderStatus.PENDING, OrderStatus.CONFIRMED, OrderStatus.CANCELLED}
            for fulfillment in order.fulfillments
        ):
            raise ValidationException(
                "An order already being fulfilled cannot be cancelled"
            )
        if order.payment is not None and order.payment.status in {
            PaymentStatus.SUCCEEDED,
            PaymentStatus.PARTIALLY_REFUNDED,
        }:
            raise ValidationException(
                "Paid orders must be refunded through the payment flow"
            )

        for item in sorted(order.items, key=lambda entry: str(entry.variant_id)):
            if item.variant_id is None:
                continue
            fulfillment = item.fulfillment
            inventory_was_consumed = (
                fulfillment.status == OrderStatus.CONFIRMED
                or fulfillment.payment_status == PaymentStatus.SUCCEEDED
            )
            if inventory_was_consumed:
                await self._inventory.restore_cancelled_order(
                    item.variant_id,
                    item.quantity,
                    reference=order.order_number,
                    performed_by=performed_by,
                )
            else:
                await self._inventory.release_reservation(
                    item.variant_id, item.quantity
                )

        if order.coupon_id is not None:
            coupon = await self._coupon_repo.get_by_id(order.coupon_id, for_update=True)
            if coupon is not None and coupon.current_uses > 0:
                await self._coupon_repo.update(
                    coupon, current_uses=coupon.current_uses - 1, refresh=False
                )

        for fulfillment in order.fulfillments:
            fulfillment.status = OrderStatus.CANCELLED
            self._db.add(fulfillment)
        order.status = OrderStatus.CANCELLED
        self._db.add(order)
        await self._db.flush()
        return await self.get_order(order.id)

    async def update_vendor_fulfillment_status(
        self, vendor_id: UUID, order_id: UUID, status: OrderStatus
    ) -> OrderFulfillment:
        fulfillments = await self._fulfillments.list_for_vendor_order(
            vendor_id, order_id, for_update=True
        )
        if not fulfillments:
            raise NotFoundException("Vendor fulfillment", order_id)

        allowed = {
            OrderStatus.CONFIRMED: {OrderStatus.PROCESSING},
            OrderStatus.PROCESSING: {OrderStatus.SHIPPED},
            OrderStatus.SHIPPED: {OrderStatus.DELIVERED},
        }
        invalid = next(
            (
                entry
                for entry in fulfillments
                if entry.status != status
                and status not in allowed.get(entry.status, set())
            ),
            None,
        )
        if invalid is not None:
            raise ValidationException(
                f"Cannot transition fulfillment from '{invalid.status}' to '{status}'"
            )

        confirmed_at = datetime.now(UTC)
        for entry in fulfillments:
            entry.status = status
            if (
                status == OrderStatus.DELIVERED
                and entry.order.payment is not None
                and entry.order.payment.provider == PaymentProvider.COD
                and entry.payment_status == PaymentStatus.PENDING
            ):
                entry.payment_status = PaymentStatus.SUCCEEDED
                entry.payment_confirmed_at = confirmed_at
            self._db.add(entry)

        await self._sync_parent_order(order_id)
        await self._sync_parent_payment(order_id)
        await self._db.flush()
        refreshed = await self._fulfillments.get_for_vendor_order(vendor_id, order_id)
        return refreshed or fulfillments[0]

    async def set_status(self, order_id: UUID, status: OrderStatus) -> Order:
        """Administrative status change applied to every active fulfillment."""
        order = await self._orders.get_with_details(order_id, for_update=True)
        if order is None:
            raise NotFoundException("Order", order_id)
        for fulfillment in order.fulfillments:
            if fulfillment.status not in {OrderStatus.CANCELLED, OrderStatus.REFUNDED}:
                fulfillment.status = status
                self._db.add(fulfillment)
        order.status = status
        self._db.add(order)
        await self._db.flush()
        return await self.get_order(order.id)

    async def _sync_parent_order(self, order_id: UUID) -> None:
        order = await self._orders.get_with_details(order_id, for_update=True)
        if order is None or not order.fulfillments:
            return
        statuses = [fulfillment.status for fulfillment in order.fulfillments]
        if all(status == OrderStatus.CANCELLED for status in statuses):
            aggregate = OrderStatus.CANCELLED
        elif all(status == OrderStatus.REFUNDED for status in statuses):
            aggregate = OrderStatus.REFUNDED
        else:
            rank = {
                OrderStatus.PENDING: 0,
                OrderStatus.CONFIRMED: 1,
                OrderStatus.PROCESSING: 2,
                OrderStatus.SHIPPED: 3,
                OrderStatus.DELIVERED: 4,
            }
            active = [status for status in statuses if status in rank]
            aggregate = min(active, key=rank.get) if active else order.status
        order.status = aggregate
        self._db.add(order)

    async def _sync_parent_payment(self, order_id: UUID) -> None:
        order = await self._orders.get_with_details(order_id, for_update=True)
        if order is None or order.payment is None or not order.fulfillments:
            return
        if all(
            fulfillment.payment_status == PaymentStatus.SUCCEEDED
            for fulfillment in order.fulfillments
        ):
            order.payment.status = PaymentStatus.SUCCEEDED
            gateway_data = dict(order.payment.gateway_data or {})
            gateway_data["all_vendor_payments_confirmed"] = True
            order.payment.gateway_data = gateway_data
            self._db.add(order.payment)

    async def _reserve_and_price(self, cart_items: list[CartItem]) -> list[dict]:
        lines: list[dict] = []
        for cart_item in sorted(cart_items, key=lambda entry: str(entry.variant_id)):
            variant = cart_item.variant
            if (
                variant is None
                or not variant.is_active
                or not variant.product.is_active
            ):
                raise ValidationException(
                    f"Variant {cart_item.variant_id} is no longer available"
                )
            await self._inventory.reserve(cart_item.variant_id, cart_item.quantity)
            unit_price = ProductVariantService.effective_price(variant)
            cart_item.unit_price = unit_price
            await self._carts.add_item(cart_item)
            lines.append(
                {
                    "vendor_id": variant.product.vendor_id,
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
    def _allocate_amount(
        amount: Decimal, vendor_subtotals: dict[UUID, Decimal]
    ) -> dict[UUID, Decimal]:
        vendor_ids = sorted(vendor_subtotals, key=str)
        if not vendor_ids:
            return {}
        amount = money(amount)
        if amount == 0:
            return {vendor_id: Decimal("0.00") for vendor_id in vendor_ids}
        base = sum(vendor_subtotals.values(), Decimal("0.00"))
        allocated: dict[UUID, Decimal] = {}
        running = Decimal("0.00")
        for vendor_id in vendor_ids[:-1]:
            share = money(amount * vendor_subtotals[vendor_id] / base)
            allocated[vendor_id] = share
            running += share
        allocated[vendor_ids[-1]] = money(amount - running)
        return allocated

    @staticmethod
    def _calculate_tax(taxable_amount: Decimal, country: str) -> Decimal:
        rates = {
            "US": Decimal("0.08"),
            "KH": Decimal("0.10"),
            "GB": Decimal("0.20"),
        }
        rate = rates.get(country.strip().upper(), Decimal("0.00"))
        return money(taxable_amount * rate)

    @staticmethod
    def _calculate_shipping(items: list[dict], address: dict) -> Decimal:
        if not items:
            return Decimal("0.00")
        country = str(address.get("country", "")).strip().upper()
        return Decimal("5.99") if country == "US" else Decimal("15.00")
