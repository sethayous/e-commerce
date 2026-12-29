"""Order and checkout orchestration."""

from __future__ import annotations

import logging
import secrets
import string
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config.settings import settings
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
from app.repositories.coupon_redemption_repository import CouponRedemptionRepository
from app.repositories.coupon_repository import CouponRepository
from app.repositories.order_fulfillment_repository import OrderFulfillmentRepository
from app.repositories.order_repository import OrderRepository
from app.repositories.payment_repository import PaymentRepository
from app.schemas.order import CheckoutRequest, normalize_idempotency_key
from app.services.common import money
from app.services.coupon_service import CouponService
from app.services.inventory_service import InventoryService
from app.services.product_variant_service import ProductVariantService

logger = logging.getLogger(__name__)

_MAX_CART_ITEM_QUANTITY = 100
_FULFILLMENT_RANK = {
    OrderStatus.PENDING: 0,
    OrderStatus.CONFIRMED: 1,
    OrderStatus.PROCESSING: 2,
    OrderStatus.SHIPPED: 3,
    OrderStatus.DELIVERED: 4,
}


class OrderService:
    """Reserve stock, snapshot order lines, and manage vendor fulfillments."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db
        self._orders = OrderRepository(db)
        self._fulfillments = OrderFulfillmentRepository(db)
        self._carts = CartRepository(db)
        self._coupon_repo = CouponRepository(db)
        self._redemptions = CouponRedemptionRepository(db)
        self._payments = PaymentRepository(db)
        self._coupons = CouponService(db)
        self._inventory = InventoryService(db)

    async def checkout(
        self,
        user_id: UUID,
        payload: CheckoutRequest,
        *,
        idempotency_key: str | None = None,
    ) -> Order:
        key = self._resolve_idempotency_key(payload, idempotency_key)
        if key is not None:
            existing = await self._orders.get_by_user_idempotency_key(user_id, key)
            if existing is not None:
                return existing

        try:
            async with self._db.begin_nested():
                order = await self._perform_checkout(user_id, payload, key)
        except (ValidationException, IntegrityError) as exc:
            if key is not None:
                existing = await self._orders.get_by_user_idempotency_key(user_id, key)
                if existing is not None:
                    return existing
            if isinstance(exc, IntegrityError):
                raise ValidationException(
                    "Checkout conflicted with another request; please retry"
                ) from exc
            raise

        detailed = await self._orders.get_with_details(order.id)
        return detailed or order

    async def _perform_checkout(
        self,
        user_id: UUID,
        payload: CheckoutRequest,
        idempotency_key: str | None,
    ) -> Order:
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
                requested_code,
                subtotal=subtotal,
                for_update=True,
                user_id=user_id,
            )
        elif cart.coupon is not None:
            coupon = await self._coupons.get_valid_coupon(
                cart.coupon.code,
                subtotal=subtotal,
                for_update=True,
                user_id=user_id,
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
            idempotency_key=idempotency_key,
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
            await self._redemptions.create(
                coupon_id=coupon.id,
                user_id=user_id,
                order_id=order.id,
            )

        await self._carts.clear_items(cart)
        await self._carts.update(cart, coupon_id=None, refresh=False)
        return order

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
        payment = await self._payments.get_by_order_id(order_id)
        if payment is not None:
            order.payment = payment
        if order.status not in {OrderStatus.PENDING, OrderStatus.CONFIRMED}:
            raise ValidationException(
                f"Order in '{order.status}' status cannot be confirmed"
            )
        if order.payment is not None and order.payment.status in {
            PaymentStatus.PARTIALLY_REFUNDED,
            PaymentStatus.REFUNDED,
        }:
            raise ValidationException(
                "An order with a refunded payment cannot be confirmed"
            )

        for fulfillment in sorted(
            order.fulfillments, key=lambda entry: str(entry.id)
        ):
            if fulfillment.status == OrderStatus.PENDING:
                for item in sorted(
                    fulfillment.items,
                    key=lambda entry: (str(entry.variant_id), str(entry.id)),
                ):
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
                fulfillment.status = OrderStatus.CONFIRMED
                self._db.add(fulfillment)
            elif fulfillment.status == OrderStatus.CANCELLED:
                continue
            elif fulfillment.status in {
                OrderStatus.PROCESSING,
                OrderStatus.SHIPPED,
                OrderStatus.DELIVERED,
            }:
                if order.status == OrderStatus.PENDING:
                    raise ValidationException(
                        f"Fulfillment is already '{fulfillment.status}'"
                    )
            elif fulfillment.status == OrderStatus.REFUNDED:
                raise ValidationException(
                    "A refunded fulfillment cannot be confirmed"
                )

        paid = (
            order.payment is not None
            and order.payment.status == PaymentStatus.SUCCEEDED
        )
        confirmed_at = datetime.now(UTC) if paid else None
        if paid:
            for fulfillment in order.fulfillments:
                if fulfillment.status == OrderStatus.CANCELLED:
                    continue
                if fulfillment.payment_status != PaymentStatus.SUCCEEDED:
                    fulfillment.payment_status = PaymentStatus.SUCCEEDED
                    self._db.add(fulfillment)
                if fulfillment.payment_confirmed_at is None:
                    fulfillment.payment_confirmed_at = confirmed_at
                    self._db.add(fulfillment)

        order.status = OrderStatus.CONFIRMED
        self._db.add(order)
        await self._db.flush()
        if paid:
            await self._record_paid_order_event(order.id)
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
        if order.payment.status in {
            PaymentStatus.PARTIALLY_REFUNDED,
            PaymentStatus.REFUNDED,
        }:
            raise ValidationException(
                "Payment cannot be submitted for a refunded order"
            )

        submitted_at = datetime.now(UTC)
        first_submission = False
        for fulfillment in order.fulfillments:
            if (
                fulfillment.status != OrderStatus.CANCELLED
                and fulfillment.payment_submitted_at is None
            ):
                fulfillment.payment_submitted_at = submitted_at
                first_submission = True
                self._db.add(fulfillment)

        gateway_data = dict(order.payment.gateway_data or {})
        if gateway_data.get("customer_marked_paid_at") is None:
            gateway_data["customer_marked_paid_at"] = submitted_at.isoformat()
        if first_submission or gateway_data:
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
        if order.status in {OrderStatus.CANCELLED, OrderStatus.REFUNDED}:
            raise ValidationException(
                f"Payment cannot be confirmed for an order in '{order.status}' status"
            )
        if (
            order.payment is None
            or order.payment.provider != PaymentProvider.ABA_PAYWAY
        ):
            raise PaymentException("This order is not using vendor ABA KHQR payment")
        if order.payment.status in {
            PaymentStatus.PARTIALLY_REFUNDED,
            PaymentStatus.REFUNDED,
        }:
            raise ValidationException(
                "Payment cannot be confirmed for a refunded order"
            )

        if all(
            entry.payment_status == PaymentStatus.SUCCEEDED for entry in fulfillments
        ):
            await self._sync_parent_order(order.id)
            await self._sync_parent_payment(order.id)
            await self._db.flush()
            await self._record_paid_order_event(order.id)
            refreshed = await self._fulfillments.get_for_vendor_order(
                vendor_id, order_id
            )
            return refreshed or fulfillment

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

        pending_entries = [
            entry
            for entry in fulfillments
            if entry.payment_status != PaymentStatus.SUCCEEDED
        ]
        unique_items = {
            item.id: item for entry in pending_entries for item in entry.items
        }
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
        for entry in pending_entries:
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
        await self._record_paid_order_event(order.id)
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
        payment = await self._payments.get_by_order_id(order_id)
        if payment is not None:
            order.payment = payment
        if order.status == OrderStatus.CANCELLED:
            return order
        if order.status == OrderStatus.REFUNDED:
            raise ValidationException("Refunded orders cannot be cancelled")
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
            PaymentStatus.REFUNDED,
        }:
            raise ValidationException(
                "Paid orders must be refunded through the payment flow"
            )
        if any(
            fulfillment.status != OrderStatus.CANCELLED
            and fulfillment.payment_status
            in {
                PaymentStatus.SUCCEEDED,
                PaymentStatus.PARTIALLY_REFUNDED,
                PaymentStatus.REFUNDED,
            }
            for fulfillment in order.fulfillments
        ):
            raise ValidationException(
                "Paid orders must be refunded through the payment flow"
            )

        for item in sorted(
            order.items,
            key=lambda entry: (str(entry.fulfillment_id), str(entry.variant_id)),
        ):
            if item.variant_id is None:
                continue
            fulfillment = item.fulfillment
            if fulfillment is None or fulfillment.status == OrderStatus.CANCELLED:
                continue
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

        await self._restore_coupon_for_order(order)

        cancelled_at = datetime.now(UTC)
        for fulfillment in order.fulfillments:
            if fulfillment.status != OrderStatus.CANCELLED:
                fulfillment.status = OrderStatus.CANCELLED
                self._db.add(fulfillment)
        if (
            order.payment is not None
            and order.payment.status
            in {PaymentStatus.PENDING, PaymentStatus.PROCESSING}
        ):
            gateway_data = dict(order.payment.gateway_data or {})
            gateway_data["cancelled_with_order_at"] = cancelled_at.isoformat()
            order.payment.status = PaymentStatus.FAILED
            order.payment.gateway_data = gateway_data
            self._db.add(order.payment)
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

        order = fulfillments[0].order
        if order.status in {OrderStatus.CANCELLED, OrderStatus.REFUNDED}:
            raise ValidationException(
                f"Fulfillment status cannot change on an order in '{order.status}' status"
            )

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
        await self._record_paid_order_event(order_id)
        refreshed = await self._fulfillments.get_for_vendor_order(vendor_id, order_id)
        return refreshed or fulfillments[0]

    async def set_status(
        self,
        order_id: UUID,
        status: OrderStatus,
        *,
        performed_by: UUID | None = None,
    ) -> Order:
        """Administrative status change constrained by the order state machine."""
        order = await self._orders.get_with_details(order_id, for_update=True)
        if order is None:
            raise NotFoundException("Order", order_id)
        if status == order.status:
            return await self.get_order(order.id)
        if status == OrderStatus.CANCELLED:
            return await self.cancel_order(order_id, performed_by=performed_by)
        if status == OrderStatus.CONFIRMED:
            return await self.confirm_order(order_id, performed_by=performed_by)

        allowed = {
            OrderStatus.CONFIRMED: {OrderStatus.PROCESSING},
            OrderStatus.PROCESSING: {OrderStatus.SHIPPED},
            OrderStatus.SHIPPED: {OrderStatus.DELIVERED},
        }
        if status not in allowed.get(order.status, set()):
            raise ValidationException(
                f"Cannot transition order from '{order.status}' to '{status}'"
            )

        active = [
            fulfillment
            for fulfillment in order.fulfillments
            if fulfillment.status
            not in {OrderStatus.CANCELLED, OrderStatus.REFUNDED}
        ]
        if not active:
            raise ValidationException(
                f"Order in '{order.status}' status has no active fulfillments"
            )
        for fulfillment in active:
            if status == OrderStatus.PROCESSING:
                valid_source = fulfillment.status in {
                    OrderStatus.CONFIRMED,
                    OrderStatus.PROCESSING,
                }
            elif status == OrderStatus.SHIPPED:
                valid_source = fulfillment.status in {
                    OrderStatus.PROCESSING,
                    OrderStatus.SHIPPED,
                }
            else:
                valid_source = fulfillment.status in {
                    OrderStatus.SHIPPED,
                    OrderStatus.DELIVERED,
                }
            if not valid_source:
                raise ValidationException(
                    f"Cannot transition fulfillment from '{fulfillment.status}' to '{status}'"
                )

        confirmed_at = datetime.now(UTC)
        for fulfillment in active:
            fulfillment.status = status
            if (
                status == OrderStatus.DELIVERED
                and order.payment is not None
                and order.payment.provider == PaymentProvider.COD
                and fulfillment.payment_status == PaymentStatus.PENDING
            ):
                fulfillment.payment_status = PaymentStatus.SUCCEEDED
                fulfillment.payment_confirmed_at = confirmed_at
            self._db.add(fulfillment)

        await self._sync_parent_order(order_id)
        await self._sync_parent_payment(order_id)
        await self._db.flush()
        await self._record_paid_order_event(order_id)
        return await self.get_order(order.id)

    async def sync_shipment_status(
        self,
        order_id: UUID,
        *,
        shipped_at: datetime | None,
        delivered_at: datetime | None,
    ) -> Order:
        """Advance order/fulfillments after an administrative shipment update."""
        order = await self._orders.get_with_details(order_id, for_update=True)
        if order is None:
            raise NotFoundException("Order", order_id)
        if order.status in {OrderStatus.CANCELLED, OrderStatus.REFUNDED}:
            raise ValidationException(
                f"Shipment cannot be updated for an order in '{order.status}' status"
            )

        target: OrderStatus | None = None
        if delivered_at is not None:
            target = OrderStatus.DELIVERED
        elif shipped_at is not None:
            target = OrderStatus.SHIPPED
        elif order.status == OrderStatus.CONFIRMED:
            target = OrderStatus.PROCESSING
        if target is None:
            return order

        current_rank = _FULFILLMENT_RANK.get(order.status)
        if (
            current_rank is not None
            and target in _FULFILLMENT_RANK
            and _FULFILLMENT_RANK[target] < current_rank
        ):
            return order

        active = [
            fulfillment
            for fulfillment in order.fulfillments
            if fulfillment.status
            not in {OrderStatus.CANCELLED, OrderStatus.REFUNDED}
        ]
        if not active:
            raise ValidationException(
                f"Order in '{order.status}' status has no active fulfillments"
            )
        for fulfillment in active:
            if target == OrderStatus.PROCESSING:
                valid_source = fulfillment.status in {
                    OrderStatus.CONFIRMED,
                    OrderStatus.PROCESSING,
                }
            elif target == OrderStatus.SHIPPED:
                valid_source = fulfillment.status in {
                    OrderStatus.CONFIRMED,
                    OrderStatus.PROCESSING,
                    OrderStatus.SHIPPED,
                }
            else:
                valid_source = fulfillment.status in {
                    OrderStatus.CONFIRMED,
                    OrderStatus.PROCESSING,
                    OrderStatus.SHIPPED,
                    OrderStatus.DELIVERED,
                }
            if not valid_source:
                raise ValidationException(
                    f"Cannot transition fulfillment from '{fulfillment.status}' to '{target}'"
                )

        confirmed_at = datetime.now(UTC)
        for fulfillment in active:
            fulfillment.status = target
            if (
                target == OrderStatus.DELIVERED
                and order.payment is not None
                and order.payment.provider == PaymentProvider.COD
                and fulfillment.payment_status == PaymentStatus.PENDING
            ):
                fulfillment.payment_status = PaymentStatus.SUCCEEDED
                fulfillment.payment_confirmed_at = confirmed_at
            self._db.add(fulfillment)

        await self._sync_parent_order(order_id)
        await self._sync_parent_payment(order_id)
        await self._db.flush()
        await self._record_paid_order_event(order_id)
        return await self.get_order(order.id)

    async def expire_stale_unpaid_orders(
        self,
        *,
        limit: int | None = None,
        now: datetime | None = None,
    ) -> dict[str, int]:
        """Cancel old unpaid orders individually, restoring stock and coupons."""
        batch_size = (
            settings.UNPAID_ORDER_EXPIRY_BATCH_SIZE if limit is None else limit
        )
        if batch_size < 1:
            raise ValidationException("limit must be positive")
        batch_size = min(batch_size, 1000)
        current = now or datetime.now(UTC)
        if current.tzinfo is None:
            current = current.replace(tzinfo=UTC)
        cutoff = current - timedelta(minutes=settings.UNPAID_ORDER_EXPIRY_MINUTES)
        candidates = await self._orders.get_stale_unpaid_orders(
            cutoff, limit=batch_size
        )
        result = {
            "examined": len(candidates),
            "cancelled": 0,
            "skipped": 0,
            "failed": 0,
        }
        for order_id in candidates:
            try:
                async with self._db.begin_nested():
                    cancelled = await self.cancel_order(order_id)
                if cancelled.status == OrderStatus.CANCELLED:
                    result["cancelled"] += 1
                else:
                    result["skipped"] += 1
            except (NotFoundException, ValidationException):
                result["skipped"] += 1
            except Exception:
                result["failed"] += 1
                logger.exception(
                    "Failed to expire stale unpaid order %s", order_id, exc_info=True
                )
        return result

    async def _record_paid_order_event(self, order_id: UUID) -> None:
        payment = await self._payments.get_by_order_id(order_id)
        if payment is None or payment.status != PaymentStatus.SUCCEEDED:
            return
        order = await self._orders.get_with_details(order_id)
        if order is None:
            return
        order.payment = payment
        from app.services.analytics_service import AnalyticsService

        await AnalyticsService(self._db).record_purchase(order)

    async def apply_full_refund_payment(
        self, order_id: UUID, *, performed_by: UUID | None = None
    ) -> Order:
        """Synchronize order state after a full payment refund."""
        order = await self._orders.get_with_details(order_id, for_update=True)
        if order is None:
            raise NotFoundException("Order", order_id)
        if order.status == OrderStatus.REFUNDED:
            return order

        previous_status = order.status
        now = datetime.now(UTC)
        if previous_status != OrderStatus.CANCELLED:
            for item in sorted(
                order.items,
                key=lambda entry: (str(entry.fulfillment_id), str(entry.variant_id)),
            ):
                if item.variant_id is None:
                    continue
                fulfillment = item.fulfillment
                if fulfillment is None or fulfillment.status in {
                    OrderStatus.CANCELLED,
                    OrderStatus.REFUNDED,
                }:
                    continue
                consumed = fulfillment.status in {
                    OrderStatus.CONFIRMED,
                    OrderStatus.PROCESSING,
                    OrderStatus.SHIPPED,
                    OrderStatus.DELIVERED,
                } or fulfillment.payment_status in {
                    PaymentStatus.SUCCEEDED,
                    PaymentStatus.PARTIALLY_REFUNDED,
                }
                if consumed:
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

            await self._restore_coupon_for_order(order)

        for fulfillment in order.fulfillments:
            fulfillment.status = OrderStatus.REFUNDED
            fulfillment.payment_status = PaymentStatus.REFUNDED
            self._db.add(fulfillment)
        if order.payment is not None:
            gateway_data = dict(order.payment.gateway_data or {})
            gateway_data["refund_completed_at"] = now.isoformat()
            order.payment.gateway_data = gateway_data
            self._db.add(order.payment)
        order.status = OrderStatus.REFUNDED
        self._db.add(order)
        await self._db.flush()
        return await self.get_order(order.id)

    async def apply_partial_refund_payment(self, order_id: UUID) -> Order:
        """Synchronize fulfillment payment state after a partial refund."""
        order = await self._orders.get_with_details(order_id, for_update=True)
        if order is None:
            raise NotFoundException("Order", order_id)
        if order.status in {OrderStatus.CANCELLED, OrderStatus.REFUNDED}:
            return order
        for fulfillment in order.fulfillments:
            if fulfillment.status in {
                OrderStatus.CANCELLED,
                OrderStatus.REFUNDED,
            }:
                continue
            if fulfillment.payment_status in {
                PaymentStatus.SUCCEEDED,
                PaymentStatus.PARTIALLY_REFUNDED,
            }:
                fulfillment.payment_status = PaymentStatus.PARTIALLY_REFUNDED
                self._db.add(fulfillment)
        await self._db.flush()
        return await self.get_order(order.id)

    async def _restore_coupon_for_order(self, order: Order) -> None:
        if order.coupon_id is None:
            return
        deleted = await self._redemptions.delete_for_order(order.id)
        if deleted:
            await self._coupon_repo.decrement_usage(order.coupon_id)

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
            active = [status for status in statuses if status in _FULFILLMENT_RANK]
            aggregate = (
                min(active, key=_FULFILLMENT_RANK.get) if active else order.status
            )
        order.status = aggregate
        self._db.add(order)

    async def _sync_parent_payment(self, order_id: UUID) -> None:
        order = await self._orders.get_with_details(order_id, for_update=True)
        if order is None or order.payment is None or not order.fulfillments:
            return
        if order.payment.status in {
            PaymentStatus.PARTIALLY_REFUNDED,
            PaymentStatus.REFUNDED,
        }:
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
            quantity = cart_item.quantity
            if (
                isinstance(quantity, bool)
                or not isinstance(quantity, int)
                or quantity <= 0
                or quantity > _MAX_CART_ITEM_QUANTITY
            ):
                raise ValidationException(
                    f"Cart item quantity must be between 1 and {_MAX_CART_ITEM_QUANTITY}"
                )
            variant = cart_item.variant
            if (
                variant is None
                or variant.product is None
                or not variant.is_active
                or not variant.product.is_active
            ):
                raise ValidationException(
                    f"Variant {cart_item.variant_id} is no longer available"
                )
            unit_price = money(ProductVariantService.effective_price(variant))
            if unit_price < 0:
                raise ValidationException("Order item price cannot be negative")
            await self._inventory.reserve(cart_item.variant_id, quantity)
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
                    "quantity": quantity,
                    "unit_price": unit_price,
                    "total_price": money(unit_price * quantity),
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
    def _resolve_idempotency_key(
        payload: CheckoutRequest, header_key: str | None
    ) -> str | None:
        try:
            payload_key = normalize_idempotency_key(payload.idempotency_key)
            normalized_header = normalize_idempotency_key(header_key)
        except ValueError as exc:
            raise ValidationException(str(exc)) from exc
        if payload_key and normalized_header and payload_key != normalized_header:
            raise ValidationException(
                "Idempotency-Key header does not match the checkout idempotency_key"
            )
        return normalized_header or payload_key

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
            share = (
                money(amount * vendor_subtotals[vendor_id] / base)
                if base > 0
                else money(amount / Decimal(len(vendor_ids)))
            )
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
