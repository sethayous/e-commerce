"""Order state-machine, cancellation, refund, and shipment integrity tests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.database.session import Base
from app.core.exceptions.http import (
    NotFoundException,
    PaymentException,
    ValidationException,
)
from app.models import (
    Inventory,
    Order,
    OrderFulfillment,
    Payment,
    Shipment,
    UserRole,
)
from app.models.enums.order import OrderStatus
from app.models.enums.payment import PaymentProvider, PaymentStatus
from app.schemas.shipment import ShipmentCreateRequest, ShipmentUpdateRequest
from app.services.order_service import OrderService
from app.services.shipment_service import ShipmentService
from app.tests.factories import (
    add_to_cart,
    checkout_payload,
    seed_coupon,
    seed_user,
    seed_variant,
)

TEST_DB_URL = "sqlite+aiosqlite:///:memory:"


@pytest_asyncio.fixture(scope="module")
async def engine():
    eng = create_async_engine(TEST_DB_URL, echo=False)
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield eng
    await eng.dispose()


@pytest_asyncio.fixture
async def db(engine):
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        yield session
        await session.rollback()


async def _inventory_for(db, variant_id) -> Inventory:
    result = await db.execute(
        select(Inventory)
        .where(Inventory.variant_id == variant_id)
        .execution_options(populate_existing=True)
    )
    return result.scalar_one()


async def _refresh(db, instance):
    await db.refresh(instance)
    return instance


async def _add_payment(
    db,
    order: Order,
    *,
    provider: PaymentProvider = PaymentProvider.COD,
    status: PaymentStatus = PaymentStatus.PENDING,
    provider_payment_id: str | None = None,
    gateway_data: dict | None = None,
) -> Payment:
    payment = Payment(
        order=order,
        provider=provider,
        provider_payment_id=provider_payment_id,
        amount=order.total_amount,
        currency="USD",
        status=status,
        refunded_amount=Decimal("0.00"),
        gateway_data=gateway_data or {},
    )
    db.add(payment)
    await db.flush()
    return payment


async def _checkout_single(
    db,
    *,
    stock: int = 10,
    quantity: int = 1,
    price: Decimal = Decimal("20.00"),
    vendor_aba_qr: str | None = None,
    customer=None,
):
    vendor = await seed_user(
        db, role=UserRole.VENDOR, aba_qr_url=vendor_aba_qr
    )
    if customer is None:
        customer = await seed_user(db)
    variant = await seed_variant(db, vendor.id, price=price, stock=stock)
    await add_to_cart(db, customer.id, variant, quantity=quantity)
    order = await OrderService(db).checkout(customer.id, checkout_payload())
    return vendor, customer, variant, order


class TestOrderStateMachine:
    @pytest.mark.asyncio
    async def test_admin_advances_cod_order_through_linear_state_machine(self, db):
        vendor, customer, variant, order = await _checkout_single(db)
        payment = await _add_payment(
            db,
            order,
            provider=PaymentProvider.COD,
            provider_payment_id=f"cod_{order.id.hex}",
        )
        service = OrderService(db)

        confirmed = await service.set_status(order.id, OrderStatus.CONFIRMED)
        assert confirmed.status == OrderStatus.CONFIRMED
        assert confirmed.fulfillments[0].status == OrderStatus.CONFIRMED
        inventory = await _inventory_for(db, variant.id)
        assert inventory.quantity_on_hand == 9
        assert inventory.quantity_reserved == 0

        processing = await service.set_status(order.id, OrderStatus.PROCESSING)
        assert processing.status == OrderStatus.PROCESSING
        assert processing.fulfillments[0].status == OrderStatus.PROCESSING

        shipped = await service.set_status(order.id, OrderStatus.SHIPPED)
        assert shipped.status == OrderStatus.SHIPPED
        assert shipped.fulfillments[0].status == OrderStatus.SHIPPED

        delivered = await service.set_status(order.id, OrderStatus.DELIVERED)
        assert delivered.status == OrderStatus.DELIVERED
        assert delivered.fulfillments[0].status == OrderStatus.DELIVERED
        assert delivered.fulfillments[0].payment_status == PaymentStatus.SUCCEEDED
        assert delivered.fulfillments[0].payment_confirmed_at is not None
        updated_payment = await db.get(Payment, payment.id)
        assert updated_payment.status == PaymentStatus.SUCCEEDED
        assert updated_payment.gateway_data["all_vendor_payments_confirmed"] is True

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("start", "target"),
        [
            (OrderStatus.PENDING, OrderStatus.PROCESSING),
            (OrderStatus.PENDING, OrderStatus.SHIPPED),
            (OrderStatus.PENDING, OrderStatus.DELIVERED),
            (OrderStatus.CONFIRMED, OrderStatus.SHIPPED),
            (OrderStatus.CONFIRMED, OrderStatus.DELIVERED),
            (OrderStatus.PROCESSING, OrderStatus.DELIVERED),
        ],
    )
    async def test_set_status_rejects_skipped_transitions(self, db, start, target):
        _vendor, _customer, _variant, order = await _checkout_single(db)
        service = OrderService(db)
        if start != OrderStatus.PENDING:
            await service.confirm_order(order.id)
        if start == OrderStatus.PROCESSING:
            await service.set_status(order.id, OrderStatus.PROCESSING)

        with pytest.raises(ValidationException, match="Cannot transition"):
            await service.set_status(order.id, target)

        refreshed = await service.get_order(order.id)
        assert refreshed.status == start

    @pytest.mark.asyncio
    async def test_set_status_rejects_backward_transitions(self, db):
        _vendor, _customer, _variant, order = await _checkout_single(db)
        service = OrderService(db)
        await service.confirm_order(order.id)
        await service.set_status(order.id, OrderStatus.PROCESSING)
        await service.set_status(order.id, OrderStatus.SHIPPED)
        await service.set_status(order.id, OrderStatus.DELIVERED)

        with pytest.raises(ValidationException, match="Cannot transition"):
            await service.set_status(order.id, OrderStatus.SHIPPED)
        assert (await service.get_order(order.id)).status == OrderStatus.DELIVERED

    @pytest.mark.asyncio
    async def test_cancelled_and_refunded_orders_cannot_be_resurrected(self, db):
        _vendor, customer, _variant, order = await _checkout_single(db)
        service = OrderService(db)
        cancelled = await service.cancel_order(order.id, customer.id)
        assert cancelled.status == OrderStatus.CANCELLED

        for target in (
            OrderStatus.CONFIRMED,
            OrderStatus.PROCESSING,
            OrderStatus.SHIPPED,
            OrderStatus.DELIVERED,
        ):
            with pytest.raises(ValidationException):
                await service.set_status(order.id, target)
        with pytest.raises(ValidationException):
            await service.confirm_order(order.id)

        _vendor2, _customer2, _variant2, order2 = await _checkout_single(db)
        refunded = await service.apply_full_refund_payment(order2.id)
        assert refunded.status == OrderStatus.REFUNDED
        for target in (
            OrderStatus.CONFIRMED,
            OrderStatus.PROCESSING,
            OrderStatus.SHIPPED,
            OrderStatus.DELIVERED,
            OrderStatus.CANCELLED,
        ):
            with pytest.raises(ValidationException):
                await service.set_status(order2.id, target)

    @pytest.mark.asyncio
    async def test_confirm_order_is_idempotent_and_does_not_reconsume_inventory(
        self, db
    ):
        _vendor, _customer, variant, order = await _checkout_single(
            db, stock=5, quantity=2
        )
        service = OrderService(db)

        first = await service.confirm_order(order.id)
        second = await service.confirm_order(order.id)

        assert first.status == OrderStatus.CONFIRMED
        assert second.status == OrderStatus.CONFIRMED
        inventory = await _inventory_for(db, variant.id)
        assert inventory.quantity_on_hand == 3
        assert inventory.quantity_reserved == 0

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "payment_status",
        [PaymentStatus.PARTIALLY_REFUNDED, PaymentStatus.REFUNDED],
    )
    async def test_confirm_order_rejects_refunded_payment(self, db, payment_status):
        _vendor, _customer, variant, order = await _checkout_single(db)
        await _add_payment(db, order, status=payment_status)
        service = OrderService(db)

        with pytest.raises(ValidationException, match="refunded payment"):
            await service.confirm_order(order.id)

        inventory = await _inventory_for(db, variant.id)
        assert inventory.quantity_on_hand == 10
        assert inventory.quantity_reserved == 1

    @pytest.mark.asyncio
    async def test_set_status_confirmed_consumes_inventory_like_confirm_order(self, db):
        _vendor, _customer, variant, order = await _checkout_single(db)
        updated = await OrderService(db).set_status(order.id, OrderStatus.CONFIRMED)

        assert updated.status == OrderStatus.CONFIRMED
        inventory = await _inventory_for(db, variant.id)
        assert inventory.quantity_on_hand == 9
        assert inventory.quantity_reserved == 0

    @pytest.mark.asyncio
    async def test_set_status_cancelled_delegates_to_cancel_order(self, db):
        _vendor, _customer, variant, order = await _checkout_single(db)
        updated = await OrderService(db).set_status(order.id, OrderStatus.CANCELLED)

        assert updated.status == OrderStatus.CANCELLED
        inventory = await _inventory_for(db, variant.id)
        assert inventory.quantity_on_hand == 10
        assert inventory.quantity_reserved == 0

    @pytest.mark.asyncio
    async def test_vendor_fulfillment_transitions_are_linear(self, db):
        vendor, _customer, _variant, order = await _checkout_single(db)
        service = OrderService(db)
        await service.confirm_order(order.id)

        with pytest.raises(ValidationException, match="Cannot transition"):
            await service.update_vendor_fulfillment_status(
                vendor.id, order.id, OrderStatus.DELIVERED
            )

        processing = await service.update_vendor_fulfillment_status(
            vendor.id, order.id, OrderStatus.PROCESSING
        )
        assert processing.status == OrderStatus.PROCESSING

        with pytest.raises(ValidationException, match="Cannot transition"):
            await service.update_vendor_fulfillment_status(
                vendor.id, order.id, OrderStatus.CONFIRMED
            )

        shipped = await service.update_vendor_fulfillment_status(
            vendor.id, order.id, OrderStatus.SHIPPED
        )
        assert shipped.status == OrderStatus.SHIPPED
        delivered = await service.update_vendor_fulfillment_status(
            vendor.id, order.id, OrderStatus.DELIVERED
        )
        assert delivered.status == OrderStatus.DELIVERED
        order_after = await service.get_order(order.id)
        assert order_after.status == OrderStatus.DELIVERED

    @pytest.mark.asyncio
    async def test_vendor_cannot_update_another_vendors_fulfillment(self, db):
        vendor, _customer, _variant, order = await _checkout_single(db)
        other_vendor = await seed_user(db, role=UserRole.VENDOR)
        service = OrderService(db)
        await service.confirm_order(order.id)

        with pytest.raises(NotFoundException):
            await service.update_vendor_fulfillment_status(
                other_vendor.id, order.id, OrderStatus.PROCESSING
            )

    @pytest.mark.asyncio
    async def test_vendor_fulfillment_updates_blocked_on_terminal_orders(self, db):
        vendor, customer, _variant, order = await _checkout_single(db)
        service = OrderService(db)
        await service.cancel_order(order.id, customer.id)

        with pytest.raises(ValidationException, match="cannot change"):
            await service.update_vendor_fulfillment_status(
                vendor.id, order.id, OrderStatus.PROCESSING
            )

        vendor2, _customer2, _variant2, order2 = await _checkout_single(db)
        await service.apply_full_refund_payment(order2.id)
        with pytest.raises(ValidationException, match="cannot change"):
            await service.update_vendor_fulfillment_status(
                vendor2.id, order2.id, OrderStatus.PROCESSING
            )


class TestAbaVendorPayments:
    @pytest.mark.asyncio
    async def test_mark_aba_submitted_records_once_and_guards_ownership_and_state(
        self, db
    ):
        vendor, customer, _variant, order = await _checkout_single(
            db, vendor_aba_qr="/static/vendor-qr/test.png"
        )
        other_customer = await seed_user(db)
        payment = await _add_payment(
            db,
            order,
            provider=PaymentProvider.ABA_PAYWAY,
            status=PaymentStatus.PENDING,
        )
        service = OrderService(db)

        first = await service.mark_aba_payments_submitted(order.id, customer.id)
        first_submitted = first.fulfillments[0].payment_submitted_at
        assert first_submitted is not None
        first_claim = first.payment.gateway_data["customer_marked_paid_at"]

        second = await service.mark_aba_payments_submitted(order.id, customer.id)
        assert second.fulfillments[0].payment_submitted_at == first_submitted
        assert second.payment.gateway_data["customer_marked_paid_at"] == first_claim

        with pytest.raises(NotFoundException):
            await service.mark_aba_payments_submitted(order.id, other_customer.id)

        await service.cancel_order(order.id, customer.id)
        with pytest.raises(ValidationException, match="cannot be submitted"):
            await service.mark_aba_payments_submitted(order.id, customer.id)

        # Payment was marked failed by cancellation, but the order terminal check
        # fires first for submitted attempts.
        assert (await db.get(Payment, payment.id)).status == PaymentStatus.FAILED

    @pytest.mark.asyncio
    async def test_mark_aba_submitted_requires_aba_and_non_refunded_payment(self, db):
        _vendor, customer, _variant, order = await _checkout_single(db)
        await _add_payment(db, order, provider=PaymentProvider.STRIPE)
        service = OrderService(db)

        with pytest.raises(PaymentException, match="not using ABA"):
            await service.mark_aba_payments_submitted(order.id, customer.id)

        _vendor2, customer2, _variant2, order2 = await _checkout_single(db)
        await _add_payment(
            db,
            order2,
            provider=PaymentProvider.ABA_PAYWAY,
            status=PaymentStatus.PARTIALLY_REFUNDED,
        )
        with pytest.raises(ValidationException, match="refunded"):
            await service.mark_aba_payments_submitted(order2.id, customer2.id)

    @pytest.mark.asyncio
    async def test_confirm_vendor_aba_payment_consumes_once_and_syncs_multi_vendor(
        self, db
    ):
        vendor_a = await seed_user(
            db, role=UserRole.VENDOR, aba_qr_url="/static/vendor-qr/a.png"
        )
        vendor_b = await seed_user(
            db, role=UserRole.VENDOR, aba_qr_url="/static/vendor-qr/b.png"
        )
        customer = await seed_user(db)
        variant_a = await seed_variant(db, vendor_a.id, stock=10)
        variant_b = await seed_variant(db, vendor_b.id, stock=10)
        await add_to_cart(db, customer.id, variant_a, quantity=1)
        await add_to_cart(db, customer.id, variant_b, quantity=1)
        order = await OrderService(db).checkout(customer.id, checkout_payload())
        payment = await _add_payment(
            db,
            order,
            provider=PaymentProvider.ABA_PAYWAY,
            status=PaymentStatus.PENDING,
            gateway_data={"attempt": 1},
        )
        service = OrderService(db)

        first = await service.confirm_vendor_aba_payment(vendor_a.id, order.id)
        assert first.status == OrderStatus.CONFIRMED
        assert first.payment_status == PaymentStatus.SUCCEEDED
        assert first.payment_confirmed_at is not None
        inventory_a = await _inventory_for(db, variant_a.id)
        inventory_b = await _inventory_for(db, variant_b.id)
        assert inventory_a.quantity_on_hand == 9
        assert inventory_a.quantity_reserved == 0
        assert inventory_b.quantity_on_hand == 10
        assert inventory_b.quantity_reserved == 1

        order_mid = await service.get_order(order.id)
        assert order_mid.status == OrderStatus.PENDING
        payment_mid = await db.get(Payment, payment.id)
        assert payment_mid.status == PaymentStatus.PENDING
        assert payment_mid.gateway_data["confirmed_vendor_ids"] == [str(vendor_a.id)]

        repeated = await service.confirm_vendor_aba_payment(vendor_a.id, order.id)
        assert repeated.payment_status == PaymentStatus.SUCCEEDED
        inventory_a = await _inventory_for(db, variant_a.id)
        assert inventory_a.quantity_on_hand == 9

        second = await service.confirm_vendor_aba_payment(vendor_b.id, order.id)
        assert second.status == OrderStatus.CONFIRMED
        assert second.payment_status == PaymentStatus.SUCCEEDED
        inventory_b = await _inventory_for(db, variant_b.id)
        assert inventory_b.quantity_on_hand == 9
        assert inventory_b.quantity_reserved == 0

        order_final = await service.get_order(order.id)
        assert order_final.status == OrderStatus.CONFIRMED
        payment_final = await db.get(Payment, payment.id)
        assert payment_final.status == PaymentStatus.SUCCEEDED
        assert payment_final.gateway_data["all_vendor_payments_confirmed"] is True
        assert sorted(payment_final.gateway_data["confirmed_vendor_ids"]) == sorted(
            [str(vendor_a.id), str(vendor_b.id)]
        )

    @pytest.mark.asyncio
    async def test_confirm_vendor_aba_payment_guards_terminal_and_refunded(self, db):
        vendor, customer, _variant, order = await _checkout_single(
            db, vendor_aba_qr="/static/vendor-qr/a.png"
        )
        payment = await _add_payment(
            db,
            order,
            provider=PaymentProvider.ABA_PAYWAY,
            status=PaymentStatus.PENDING,
        )
        service = OrderService(db)
        await service.cancel_order(order.id, customer.id)
        with pytest.raises(ValidationException, match="cannot be confirmed"):
            await service.confirm_vendor_aba_payment(vendor.id, order.id)

        vendor2, _customer2, _variant2, order2 = await _checkout_single(
            db, vendor_aba_qr="/static/vendor-qr/b.png"
        )
        await _add_payment(
            db,
            order2,
            provider=PaymentProvider.ABA_PAYWAY,
            status=PaymentStatus.REFUNDED,
        )
        with pytest.raises(ValidationException, match="refunded"):
            await service.confirm_vendor_aba_payment(vendor2.id, order2.id)
        assert (await db.get(Payment, payment.id)).status == PaymentStatus.FAILED

    @pytest.mark.asyncio
    async def test_confirm_vendor_aba_rejects_non_aba_and_invalid_states(self, db):
        vendor, _customer, _variant, order = await _checkout_single(db)
        await _add_payment(db, order, provider=PaymentProvider.STRIPE)
        service = OrderService(db)
        with pytest.raises(PaymentException, match="not using vendor ABA"):
            await service.confirm_vendor_aba_payment(vendor.id, order.id)

        vendor2, _customer2, _variant2, order2 = await _checkout_single(
            db, vendor_aba_qr="/static/vendor-qr/b.png"
        )
        await _add_payment(
            db,
            order2,
            provider=PaymentProvider.ABA_PAYWAY,
            status=PaymentStatus.PENDING,
        )
        await service.confirm_vendor_aba_payment(vendor2.id, order2.id)
        # Advance fulfillment to processing; a second pending vendor payment
        # confirmation is still valid only for pending fulfillments. Marking
        # it back to pending simulates legacy inconsistent data.
        fulfillment = (
            await db.execute(
                select(OrderFulfillment).where(OrderFulfillment.order_id == order2.id)
            )
        ).scalar_one()
        fulfillment.status = OrderStatus.PROCESSING
        fulfillment.payment_status = PaymentStatus.PENDING
        await db.flush()

        with pytest.raises(ValidationException, match="Payment cannot be confirmed"):
            await service.confirm_vendor_aba_payment(vendor2.id, order2.id)

    @pytest.mark.asyncio
    async def test_confirm_vendor_aba_requires_vendor_ownership(self, db):
        vendor, _customer, _variant, order = await _checkout_single(
            db, vendor_aba_qr="/static/vendor-qr/a.png"
        )
        other_vendor = await seed_user(db, role=UserRole.VENDOR)
        await _add_payment(
            db,
            order,
            provider=PaymentProvider.ABA_PAYWAY,
            status=PaymentStatus.PENDING,
        )

        with pytest.raises(NotFoundException):
            await OrderService(db).confirm_vendor_aba_payment(
                other_vendor.id, order.id
            )


class TestOrderCancellationIntegrity:
    @pytest.mark.asyncio
    async def test_cancel_blocks_paid_and_partially_refunded_orders(self, db):
        for status in (PaymentStatus.SUCCEEDED, PaymentStatus.PARTIALLY_REFUNDED):
            _vendor, customer, variant, order = await _checkout_single(db)
            await _add_payment(db, order, status=status)

            with pytest.raises(ValidationException, match="Paid orders must be refunded"):
                await OrderService(db).cancel_order(order.id, customer.id)

            inventory = await _inventory_for(db, variant.id)
            assert inventory.quantity_on_hand == 10
            assert inventory.quantity_reserved == 1

    @pytest.mark.asyncio
    async def test_cancel_blocks_fulfillment_marked_paid_without_payment_record(
        self, db
    ):
        _vendor, customer, variant, order = await _checkout_single(db)
        service = OrderService(db)
        await service.confirm_order(order.id)
        fulfillment = (
            await db.execute(
                select(OrderFulfillment).where(OrderFulfillment.order_id == order.id)
            )
        ).scalar_one()
        fulfillment.payment_status = PaymentStatus.SUCCEEDED
        await db.flush()

        with pytest.raises(ValidationException, match="Paid orders must be refunded"):
            await service.cancel_order(order.id, customer.id)

        inventory = await _inventory_for(db, variant.id)
        assert inventory.quantity_on_hand == 9

    @pytest.mark.asyncio
    async def test_cancel_blocks_active_fulfillments(self, db):
        _vendor, customer, variant, order = await _checkout_single(db)
        service = OrderService(db)
        await service.confirm_order(order.id)
        await service.set_status(order.id, OrderStatus.PROCESSING)

        with pytest.raises(ValidationException, match="already being fulfilled"):
            await service.cancel_order(order.id, customer.id)

        inventory = await _inventory_for(db, variant.id)
        assert inventory.quantity_on_hand == 9

    @pytest.mark.asyncio
    async def test_cancel_confirmed_order_restores_consumed_inventory(self, db):
        _vendor, customer, variant, order = await _checkout_single(
            db, stock=5, quantity=2
        )
        service = OrderService(db)
        await service.confirm_order(order.id)
        inventory = await _inventory_for(db, variant.id)
        assert inventory.quantity_on_hand == 3
        assert inventory.quantity_reserved == 0

        cancelled = await service.cancel_order(order.id, customer.id)

        assert cancelled.status == OrderStatus.CANCELLED
        inventory = await _inventory_for(db, variant.id)
        assert inventory.quantity_on_hand == 5
        assert inventory.quantity_reserved == 0

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "payment_status", [PaymentStatus.PENDING, PaymentStatus.PROCESSING]
    )
    async def test_cancel_confirmed_order_marks_unpaid_payment_failed(
        self, db, payment_status
    ):
        _vendor, customer, variant, order = await _checkout_single(db)
        payment = await _add_payment(db, order, status=payment_status)
        service = OrderService(db)
        await service.confirm_order(order.id)

        cancelled = await service.cancel_order(order.id, customer.id)

        assert cancelled.status == OrderStatus.CANCELLED
        updated_payment = await db.get(Payment, payment.id)
        assert updated_payment.status == PaymentStatus.FAILED
        assert updated_payment.gateway_data["cancelled_with_order_at"]
        inventory = await _inventory_for(db, variant.id)
        assert inventory.quantity_on_hand == 10

    @pytest.mark.asyncio
    async def test_cancel_refunded_order_is_rejected(self, db):
        _vendor, customer, _variant, order = await _checkout_single(db)
        service = OrderService(db)
        await service.apply_full_refund_payment(order.id)

        with pytest.raises(ValidationException, match="Refunded orders cannot"):
            await service.cancel_order(order.id, customer.id)

    @pytest.mark.asyncio
    async def test_cancel_scopes_order_to_owner(self, db):
        _vendor, _customer, _variant, order = await _checkout_single(db)
        other = await seed_user(db)

        with pytest.raises(NotFoundException):
            await OrderService(db).cancel_order(order.id, other.id)


class TestShipmentSyncIntegrity:
    @pytest.mark.asyncio
    async def test_shipment_create_and_update_advance_order_status(self, db):
        _vendor, customer, variant, order = await _checkout_single(db)
        order_service = OrderService(db)
        shipment_service = ShipmentService(db)
        await order_service.confirm_order(order.id)

        shipped_at = datetime(2026, 1, 1, 10, 0)
        estimated = datetime(2026, 1, 3, 10, 0)
        delivered_at = datetime(2026, 1, 2, 15, 0)
        shipment = await shipment_service.create(
            ShipmentCreateRequest(
                order_id=order.id,
                carrier="KH Post",
                tracking_number="TRACK-1",
                shipped_at=shipped_at,
                estimated_delivery=estimated,
            )
        )
        assert shipment.tracking_number == "TRACK-1"
        after_create = await order_service.get_order(order.id)
        assert after_create.status == OrderStatus.SHIPPED
        assert after_create.fulfillments[0].status == OrderStatus.SHIPPED

        updated = await shipment_service.update(
            shipment.id,
            ShipmentUpdateRequest(delivered_at=delivered_at),
        )
        assert updated.delivered_at is not None
        after_delivery = await order_service.get_order(order.id)
        assert after_delivery.status == OrderStatus.DELIVERED
        assert after_delivery.fulfillments[0].status == OrderStatus.DELIVERED
        inventory = await _inventory_for(db, variant.id)
        assert inventory.quantity_on_hand == 9
        assert inventory.quantity_reserved == 0

    @pytest.mark.asyncio
    async def test_shipment_without_shipped_date_moves_confirmed_order_to_processing(
        self, db
    ):
        _vendor, _customer, _variant, order = await _checkout_single(db)
        order_service = OrderService(db)
        await order_service.confirm_order(order.id)

        await ShipmentService(db).create(
            ShipmentCreateRequest(order_id=order.id, carrier="KH Post")
        )

        refreshed = await order_service.get_order(order.id)
        assert refreshed.status == OrderStatus.PROCESSING
        assert refreshed.fulfillments[0].status == OrderStatus.PROCESSING

    @pytest.mark.asyncio
    async def test_shipment_timestamps_cannot_be_cleared_or_moved_earlier(self, db):
        _vendor, _customer, _variant, order = await _checkout_single(db)
        order_service = OrderService(db)
        shipment_service = ShipmentService(db)
        await order_service.confirm_order(order.id)
        shipped_at = datetime(2026, 2, 1, 9, 0)
        delivered_at = datetime(2026, 2, 2, 9, 0)
        shipment = await shipment_service.create(
            ShipmentCreateRequest(
                order_id=order.id,
                carrier="KH Post",
                shipped_at=shipped_at,
                delivered_at=delivered_at,
            )
        )

        with pytest.raises(ValidationException, match="shipped_at cannot be cleared"):
            await shipment_service.update(
                shipment.id, ShipmentUpdateRequest(shipped_at=None)
            )
        with pytest.raises(
            ValidationException, match="delivered_at cannot be cleared"
        ):
            await shipment_service.update(
                shipment.id, ShipmentUpdateRequest(delivered_at=None)
            )
        with pytest.raises(ValidationException, match="shipped_at cannot be moved"):
            await shipment_service.update(
                shipment.id,
                ShipmentUpdateRequest(
                    shipped_at=shipped_at - timedelta(hours=1)
                ),
            )
        with pytest.raises(ValidationException, match="delivered_at cannot be moved"):
            await shipment_service.update(
                shipment.id,
                ShipmentUpdateRequest(
                    delivered_at=delivered_at - timedelta(hours=1)
                ),
            )

        # Timezone-aware and naive values compare safely across SQLite and
        # PostgreSQL storage representations.
        moved = await shipment_service.update(
            shipment.id,
            ShipmentUpdateRequest(
                shipped_at=datetime(2026, 2, 1, 9, 0, tzinfo=UTC)
            ),
        )
        assert moved.shipped_at is not None

    @pytest.mark.asyncio
    async def test_shipment_timeline_validation(self, db):
        _vendor, _customer, _variant, order = await _checkout_single(db)
        order_service = OrderService(db)
        shipment_service = ShipmentService(db)
        await order_service.confirm_order(order.id)

        with pytest.raises(ValidationException, match="delivered_at requires"):
            await shipment_service.create(
                ShipmentCreateRequest(
                    order_id=order.id,
                    carrier="KH Post",
                    delivered_at=datetime(2026, 2, 2, 9, 0),
                )
            )
        shipped_at = datetime(2026, 2, 2, 9, 0)
        with pytest.raises(ValidationException, match="estimated_delivery"):
            await shipment_service.create(
                ShipmentCreateRequest(
                    order_id=order.id,
                    carrier="KH Post",
                    shipped_at=shipped_at,
                    estimated_delivery=shipped_at - timedelta(hours=1),
                )
            )
        with pytest.raises(ValidationException, match="delivered_at cannot be earlier"):
            await shipment_service.create(
                ShipmentCreateRequest(
                    order_id=order.id,
                    carrier="KH Post",
                    shipped_at=shipped_at,
                    delivered_at=shipped_at - timedelta(hours=1),
                )
            )

    @pytest.mark.asyncio
    async def test_shipment_creation_requires_shippable_order_and_uniqueness(self, db):
        _vendor, customer, _variant, order = await _checkout_single(db)
        order_service = OrderService(db)
        shipment_service = ShipmentService(db)

        with pytest.raises(ValidationException, match="cannot be shipped"):
            await shipment_service.create(
                ShipmentCreateRequest(order_id=order.id, carrier="KH Post")
            )

        await order_service.confirm_order(order.id)
        await shipment_service.create(
            ShipmentCreateRequest(order_id=order.id, carrier="KH Post")
        )
        from app.core.exceptions.http import ConflictException

        with pytest.raises(ConflictException):
            await shipment_service.create(
                ShipmentCreateRequest(order_id=order.id, carrier="KH Post")
            )

        _vendor2, customer2, _variant2, order2 = await _checkout_single(db)
        await order_service.confirm_order(order2.id)
        await order_service.cancel_order(order2.id, customer2.id)
        with pytest.raises(ValidationException, match="cannot be shipped"):
            await shipment_service.create(
                ShipmentCreateRequest(order_id=order2.id, carrier="KH Post")
            )

    @pytest.mark.asyncio
    async def test_shipment_updates_blocked_for_terminal_orders(self, db):
        _vendor, customer, _variant, order = await _checkout_single(db)
        order_service = OrderService(db)
        shipment_service = ShipmentService(db)
        await order_service.confirm_order(order.id)
        shipment = await shipment_service.create(
            ShipmentCreateRequest(order_id=order.id, carrier="KH Post")
        )
        # Simulate legacy inconsistent data: an order cancelled after a
        # shipment row existed.
        cancelled_order = await order_service.get_order(order.id)
        cancelled_order.status = OrderStatus.CANCELLED
        await db.flush()

        with pytest.raises(ValidationException, match="cannot be updated"):
            await shipment_service.update(
                shipment.id,
                ShipmentUpdateRequest(
                    shipped_at=datetime(2026, 3, 1, 9, 0)
                ),
            )

        _vendor2, _customer2, _variant2, order2 = await _checkout_single(db)
        await order_service.confirm_order(order2.id)
        shipment2 = await shipment_service.create(
            ShipmentCreateRequest(order_id=order2.id, carrier="KH Post")
        )
        await order_service.apply_full_refund_payment(order2.id)
        with pytest.raises(ValidationException, match="cannot be updated"):
            await shipment_service.update(
                shipment2.id,
                ShipmentUpdateRequest(
                    shipped_at=datetime(2026, 3, 1, 9, 0)
                ),
            )

    @pytest.mark.asyncio
    async def test_sync_shipment_status_never_downgrades_delivered_order(self, db):
        _vendor, _customer, _variant, order = await _checkout_single(db)
        service = OrderService(db)
        await service.confirm_order(order.id)
        await service.set_status(order.id, OrderStatus.PROCESSING)
        await service.set_status(order.id, OrderStatus.SHIPPED)
        await service.set_status(order.id, OrderStatus.DELIVERED)

        result = await service.sync_shipment_status(
            order.id,
            shipped_at=datetime(2026, 4, 1, 9, 0),
            delivered_at=None,
        )

        assert result.status == OrderStatus.DELIVERED
        shipment_result = await service.sync_shipment_status(
            order.id,
            shipped_at=None,
            delivered_at=None,
        )
        assert shipment_result.status == OrderStatus.DELIVERED

    @pytest.mark.asyncio
    async def test_sync_shipment_status_rejects_terminal_orders(self, db):
        _vendor, customer, _variant, order = await _checkout_single(db)
        service = OrderService(db)
        await service.cancel_order(order.id, customer.id)

        with pytest.raises(ValidationException, match="Shipment cannot be updated"):
            await service.sync_shipment_status(
                order.id,
                shipped_at=datetime(2026, 4, 1, 9, 0),
                delivered_at=None,
            )

    @pytest.mark.asyncio
    async def test_delivered_cod_shipment_marks_payment_succeeded(self, db):
        _vendor, _customer, _variant, order = await _checkout_single(db)
        payment = await _add_payment(
            db,
            order,
            provider=PaymentProvider.COD,
            provider_payment_id=f"cod_{order.id.hex}",
        )
        order_service = OrderService(db)
        await order_service.confirm_order(order.id)
        shipped_at = datetime(2026, 5, 1, 9, 0)
        shipment = await ShipmentService(db).create(
            ShipmentCreateRequest(
                order_id=order.id,
                carrier="KH Post",
                shipped_at=shipped_at,
            )
        )
        await ShipmentService(db).update(
            shipment.id,
            ShipmentUpdateRequest(
                delivered_at=datetime(2026, 5, 2, 9, 0)
            ),
        )

        refreshed = await order_service.get_order(order.id)
        assert refreshed.status == OrderStatus.DELIVERED
        assert refreshed.fulfillments[0].payment_status == PaymentStatus.SUCCEEDED
        updated_payment = await db.get(Payment, payment.id)
        assert updated_payment.status == PaymentStatus.SUCCEEDED


class TestRefundSyncIntegrity:
    @pytest.mark.asyncio
    async def test_full_refund_restores_all_vendors_and_coupon_once(self, db):
        vendor_a = await seed_user(db, role=UserRole.VENDOR)
        vendor_b = await seed_user(db, role=UserRole.VENDOR)
        customer = await seed_user(db)
        variant_a = await seed_variant(db, vendor_a.id, stock=10)
        variant_b = await seed_variant(db, vendor_b.id, stock=10)
        await add_to_cart(db, customer.id, variant_a, quantity=2)
        await add_to_cart(db, customer.id, variant_b, quantity=1)
        coupon = await seed_coupon(db, code="MULTIREFUND", max_uses=5)
        service = OrderService(db)
        order = await service.checkout(
            customer.id, checkout_payload(coupon_code="MULTIREFUND")
        )
        await _add_payment(
            db,
            order,
            provider=PaymentProvider.STRIPE,
            status=PaymentStatus.SUCCEEDED,
            provider_payment_id="cs_multi_refund",
        )
        await service.confirm_order(order.id)
        inventory_a = await _inventory_for(db, variant_a.id)
        inventory_b = await _inventory_for(db, variant_b.id)
        assert inventory_a.quantity_on_hand == 8
        assert inventory_b.quantity_on_hand == 9
        await db.refresh(coupon)
        assert coupon.current_uses == 1

        refunded = await service.apply_full_refund_payment(order.id)
        assert refunded.status == OrderStatus.REFUNDED
        assert all(
            fulfillment.status == OrderStatus.REFUNDED
            and fulfillment.payment_status == PaymentStatus.REFUNDED
            for fulfillment in refunded.fulfillments
        )
        inventory_a = await _inventory_for(db, variant_a.id)
        inventory_b = await _inventory_for(db, variant_b.id)
        assert inventory_a.quantity_on_hand == 10
        assert inventory_b.quantity_on_hand == 10
        await db.refresh(coupon)
        assert coupon.current_uses == 0

        again = await service.apply_full_refund_payment(order.id)
        assert again.status == OrderStatus.REFUNDED
        inventory_a = await _inventory_for(db, variant_a.id)
        inventory_b = await _inventory_for(db, variant_b.id)
        assert inventory_a.quantity_on_hand == 10
        assert inventory_b.quantity_on_hand == 10
        await db.refresh(coupon)
        assert coupon.current_uses == 0

    @pytest.mark.asyncio
    async def test_partial_refund_skips_cancelled_fulfillments(self, db):
        vendor_a = await seed_user(db, role=UserRole.VENDOR)
        vendor_b = await seed_user(db, role=UserRole.VENDOR)
        customer = await seed_user(db)
        variant_a = await seed_variant(db, vendor_a.id, stock=10)
        variant_b = await seed_variant(db, vendor_b.id, stock=10)
        await add_to_cart(db, customer.id, variant_a, quantity=1)
        await add_to_cart(db, customer.id, variant_b, quantity=1)
        service = OrderService(db)
        order = await service.checkout(customer.id, checkout_payload())
        await _add_payment(
            db,
            order,
            provider=PaymentProvider.STRIPE,
            status=PaymentStatus.SUCCEEDED,
            provider_payment_id="cs_partial_cancelled",
        )
        await service.confirm_order(order.id)
        cancelled_fulfillment = next(
            fulfillment
            for fulfillment in order.fulfillments
            if fulfillment.vendor_id == vendor_b.id
        )
        cancelled_fulfillment.status = OrderStatus.CANCELLED
        await db.flush()

        updated = await service.apply_partial_refund_payment(order.id)

        assert updated.status == OrderStatus.CONFIRMED
        for fulfillment in updated.fulfillments:
            if fulfillment.vendor_id == vendor_b.id:
                assert fulfillment.status == OrderStatus.CANCELLED
                # Cancelled fulfillments keep their recorded payment state;
                # only active fulfillments are marked partially refunded.
                assert fulfillment.payment_status == PaymentStatus.SUCCEEDED
            else:
                assert fulfillment.payment_status == PaymentStatus.PARTIALLY_REFUNDED
        inventory_a = await _inventory_for(db, variant_a.id)
        inventory_b = await _inventory_for(db, variant_b.id)
        assert inventory_a.quantity_on_hand == 9
        assert inventory_b.quantity_on_hand == 9

    @pytest.mark.asyncio
    async def test_partial_refund_on_terminal_order_is_noop(self, db):
        _vendor, customer, _variant, order = await _checkout_single(db)
        service = OrderService(db)
        await service.cancel_order(order.id, customer.id)

        result = await service.apply_partial_refund_payment(order.id)

        assert result.status == OrderStatus.CANCELLED
        shipment_rows = (
            await db.execute(select(Shipment))
        ).scalars().all()
        assert all(row.order_id != order.id for row in shipment_rows)
