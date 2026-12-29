"""Unit tests for stale unpaid-order expiry, restoration, and isolation."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config.settings import settings
from app.core.database.session import Base
from app.core.exceptions.http import ValidationException
from app.models import (
    BehaviorEvent,
    CouponRedemption,
    EventType,
    Inventory,
    Order,
    OrderFulfillment,
    Payment,
    UserRole,
)
from app.models.enums.order import OrderStatus
from app.models.enums.payment import PaymentProvider, PaymentStatus
from app.schemas.shipment import ShipmentCreateRequest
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


async def _order_for(db, order_id) -> Order:
    result = await db.execute(
        select(Order)
        .where(Order.id == order_id)
        .execution_options(populate_existing=True)
    )
    return result.scalar_one()


async def _checkout_single(
    db,
    *,
    stock: int = 10,
    quantity: int = 1,
    coupon_code: str | None = None,
):
    vendor = await seed_user(db, role=UserRole.VENDOR)
    customer = await seed_user(db)
    variant = await seed_variant(
        db, vendor.id, price=Decimal("20.00"), stock=stock
    )
    await add_to_cart(db, customer.id, variant, quantity=quantity)
    order = await OrderService(db).checkout(
        customer.id, checkout_payload(coupon_code=coupon_code)
    )
    return vendor, customer, variant, order


async def _add_payment(
    db,
    order: Order,
    *,
    provider: PaymentProvider = PaymentProvider.STRIPE,
    status: PaymentStatus = PaymentStatus.PENDING,
) -> Payment:
    payment = Payment(
        order_id=order.id,
        provider=provider,
        amount=order.total_amount,
        currency="USD",
        status=status,
        refunded_amount=Decimal("0.00"),
        gateway_data={},
    )
    db.add(payment)
    await db.flush()
    return payment


async def _age_order(db, order: Order, *, minutes: int, now: datetime) -> None:
    order.created_at = now - timedelta(minutes=minutes)
    db.add(order)
    await db.flush()


class TestExpireStaleUnpaidOrders:
    @pytest.mark.asyncio
    async def test_pending_order_is_cancelled_and_reservation_released(self, db):
        _vendor, _customer, variant, order = await _checkout_single(
            db, stock=5, quantity=2
        )
        now = datetime.now(UTC)
        await _age_order(db, order, minutes=120, now=now)

        inventory = await _inventory_for(db, variant.id)
        assert inventory.quantity_on_hand == 5
        assert inventory.quantity_reserved == 2

        result = await OrderService(db).expire_stale_unpaid_orders(now=now)

        assert result == {
            "examined": 1,
            "cancelled": 1,
            "skipped": 0,
            "failed": 0,
        }
        updated = await _order_for(db, order.id)
        assert updated.status == OrderStatus.CANCELLED
        fulfillment = (
            await db.execute(
                select(OrderFulfillment)
                .where(OrderFulfillment.order_id == order.id)
                .execution_options(populate_existing=True)
            )
        ).scalar_one()
        assert fulfillment.status == OrderStatus.CANCELLED
        inventory = await _inventory_for(db, variant.id)
        assert inventory.quantity_on_hand == 5
        assert inventory.quantity_reserved == 0

    @pytest.mark.asyncio
    async def test_confirmed_unpaid_order_restores_stock_coupon_and_fails_payment(
        self, db
    ):
        coupon = await seed_coupon(
            db, code="EXPIRE10", discount_type="percentage", max_uses=5
        )
        _vendor, _customer, variant, order = await _checkout_single(
            db, stock=5, quantity=2, coupon_code=coupon.code
        )
        await db.refresh(coupon)
        assert coupon.current_uses == 1
        redemptions = (
            await db.execute(
                select(CouponRedemption).where(
                    CouponRedemption.order_id == order.id
                )
            )
        ).scalars().all()
        assert len(redemptions) == 1

        payment = await _add_payment(db, order, status=PaymentStatus.PROCESSING)
        service = OrderService(db)
        await service.confirm_order(order.id)
        inventory = await _inventory_for(db, variant.id)
        assert inventory.quantity_on_hand == 3
        assert inventory.quantity_reserved == 0

        now = datetime.now(UTC)
        await _age_order(db, order, minutes=90, now=now)

        result = await service.expire_stale_unpaid_orders(now=now)

        assert result["cancelled"] == 1
        updated = await _order_for(db, order.id)
        assert updated.status == OrderStatus.CANCELLED

        inventory = await _inventory_for(db, variant.id)
        assert inventory.quantity_on_hand == 5
        assert inventory.quantity_reserved == 0

        await db.refresh(coupon)
        assert coupon.current_uses == 0
        remaining = (
            await db.execute(
                select(CouponRedemption).where(
                    CouponRedemption.order_id == order.id
                )
            )
        ).scalars().all()
        assert remaining == []

        payment_row = (
            await db.execute(
                select(Payment)
                .where(Payment.id == payment.id)
                .execution_options(populate_existing=True)
            )
        ).scalar_one()
        assert payment_row.status == PaymentStatus.FAILED
        assert payment_row.gateway_data.get("cancelled_with_order_at")
        purchase_events = (
            await db.execute(
                select(BehaviorEvent).where(
                    BehaviorEvent.event_type == EventType.PURCHASE
                )
            )
        ).scalars().all()
        assert purchase_events == []

    @pytest.mark.asyncio
    async def test_repeated_expiry_does_not_double_restore_stock_or_coupon(
        self, db, monkeypatch
    ):
        coupon = await seed_coupon(db, code="ONCE10", max_uses=5)
        _vendor, _customer, variant, order = await _checkout_single(
            db, stock=5, quantity=2, coupon_code=coupon.code
        )
        now = datetime.now(UTC)
        await _age_order(db, order, minutes=120, now=now)
        service = OrderService(db)

        first = await service.expire_stale_unpaid_orders(now=now)
        assert first["cancelled"] == 1

        second = await service.expire_stale_unpaid_orders(now=now)
        assert second == {
            "examined": 0,
            "cancelled": 0,
            "skipped": 0,
            "failed": 0,
        }

        async def stale_candidate(*_args, **_kwargs):
            return [order.id]

        monkeypatch.setattr(
            service._orders, "get_stale_unpaid_orders", stale_candidate
        )
        raced = await service.expire_stale_unpaid_orders(now=now)
        assert raced["examined"] == 1

        inventory = await _inventory_for(db, variant.id)
        assert inventory.quantity_on_hand == 5
        assert inventory.quantity_reserved == 0
        await db.refresh(coupon)
        assert coupon.current_uses == 0
        updated = await _order_for(db, order.id)
        assert updated.status == OrderStatus.CANCELLED

    @pytest.mark.asyncio
    async def test_ineligible_orders_are_not_expired(self, db):
        vendor, customer, variant, recent = await _checkout_single(db)
        service = OrderService(db)
        now = datetime.now(UTC)

        # Recent unpaid order stays pending (inside cutoff window).
        await _age_order(db, recent, minutes=10, now=now)

        # Paid order is skipped.
        _v2, _c2, _var2, paid = await _checkout_single(db)
        await _add_payment(db, paid, status=PaymentStatus.SUCCEEDED)
        await _age_order(db, paid, minutes=120, now=now)

        # Paid fulfillment on a pending parent payment is skipped.
        _v3, _c3, _var3, fulfillment_paid = await _checkout_single(db)
        await service.confirm_order(fulfillment_paid.id)
        fulfillment = (
            await db.execute(
                select(OrderFulfillment).where(
                    OrderFulfillment.order_id == fulfillment_paid.id
                )
            )
        ).scalar_one()
        fulfillment.payment_status = PaymentStatus.SUCCEEDED
        db.add(fulfillment)
        await _age_order(db, fulfillment_paid, minutes=120, now=now)

        # Order already in processing fulfillment is skipped.
        _v4, _c4, _var4, processing = await _checkout_single(db)
        await service.confirm_order(processing.id)
        await service.set_status(processing.id, OrderStatus.PROCESSING)
        await _age_order(db, processing, minutes=120, now=now)

        # Order with a shipment is skipped.
        _v5, _c5, _var5, shipped = await _checkout_single(db)
        await service.confirm_order(shipped.id)
        await ShipmentService(db).create(
            ShipmentCreateRequest(
                order_id=shipped.id,
                carrier="KH Post",
                tracking_number="TRACK-EXP",
                shipped_at=now - timedelta(hours=3),
                estimated_delivery=now - timedelta(hours=1),
            )
        )
        await _age_order(db, shipped, minutes=240, now=now)

        result = await service.expire_stale_unpaid_orders(now=now)

        assert result == {
            "examined": 0,
            "cancelled": 0,
            "skipped": 0,
            "failed": 0,
        }
        for order_id in (
            recent.id,
            paid.id,
            fulfillment_paid.id,
            processing.id,
            shipped.id,
        ):
            assert (await _order_for(db, order_id)).status != OrderStatus.CANCELLED

    @pytest.mark.asyncio
    async def test_confirmed_stale_order_is_eligible_and_cutoff_uses_setting(
        self, db, monkeypatch
    ):
        monkeypatch.setattr(settings, "UNPAID_ORDER_EXPIRY_MINUTES", 30)
        service = OrderService(db)
        now = datetime.now(UTC)

        _v1, _c1, _var1, older = await _checkout_single(db)
        await service.confirm_order(older.id)
        await _age_order(db, older, minutes=45, now=now)

        _v2, _c2, _var2, newer = await _checkout_single(db)
        await _age_order(db, newer, minutes=20, now=now)

        result = await service.expire_stale_unpaid_orders(now=now)

        assert result == {
            "examined": 1,
            "cancelled": 1,
            "skipped": 0,
            "failed": 0,
        }
        assert (await _order_for(db, older.id)).status == OrderStatus.CANCELLED
        assert (await _order_for(db, newer.id)).status == OrderStatus.PENDING

    @pytest.mark.asyncio
    async def test_batch_limit_processes_oldest_first(self, db):
        service = OrderService(db)
        now = datetime.now(UTC)
        orders = []
        for minutes_ago in (180, 120, 60):
            _v, _c, _var, order = await _checkout_single(db)
            await _age_order(db, order, minutes=minutes_ago, now=now)
            orders.append(order)

        first = await service.expire_stale_unpaid_orders(limit=2, now=now)
        assert first["examined"] == 2
        assert first["cancelled"] == 2
        assert (await _order_for(db, orders[0].id)).status == OrderStatus.CANCELLED
        assert (await _order_for(db, orders[1].id)).status == OrderStatus.CANCELLED
        assert (await _order_for(db, orders[2].id)).status == OrderStatus.PENDING

        second = await service.expire_stale_unpaid_orders(limit=2, now=now)
        assert second["examined"] == 1
        assert second["cancelled"] == 1
        assert (await _order_for(db, orders[2].id)).status == OrderStatus.CANCELLED

        with pytest.raises(ValidationException):
            await service.expire_stale_unpaid_orders(limit=0, now=now)

    @pytest.mark.asyncio
    async def test_failures_are_isolated_per_order_and_savepoints_roll_back(
        self, db, monkeypatch
    ):
        _v1, _c1, _var1, paid = await _checkout_single(db)
        await _add_payment(db, paid, status=PaymentStatus.SUCCEEDED)

        _v2, _c2, crash_variant, crashing = await _checkout_single(db)
        _v3, _c3, _var3, healthy = await _checkout_single(db)
        paid_id = paid.id
        crashing_id = crashing.id
        healthy_id = healthy.id
        crash_variant_id = crash_variant.id

        now = datetime.now(UTC)
        for order in (paid, crashing, healthy):
            await _age_order(db, order, minutes=120, now=now)

        service = OrderService(db)
        original_cancel = service.cancel_order

        async def flaky_cancel(order_id, *args, **kwargs):
            if order_id == crashing_id:
                await service._inventory.release_reservation(
                    crash_variant_id, 1
                )
                raise RuntimeError("simulated expiry failure")
            return await original_cancel(order_id, *args, **kwargs)

        async def stale_candidates(*_args, **_kwargs):
            return [paid_id, crashing_id, healthy_id]

        monkeypatch.setattr(service, "cancel_order", flaky_cancel)
        monkeypatch.setattr(
            service._orders, "get_stale_unpaid_orders", stale_candidates
        )

        result = await service.expire_stale_unpaid_orders(now=now)

        assert result == {
            "examined": 3,
            "cancelled": 1,
            "skipped": 1,
            "failed": 1,
        }
        # Paid order raised ValidationException and was skipped.
        assert (await _order_for(db, paid_id)).status == OrderStatus.PENDING
        # Crash order's savepoint rolled back the reservation release.
        assert (await _order_for(db, crashing_id)).status == OrderStatus.PENDING
        crash_inventory = await _inventory_for(db, crash_variant_id)
        assert crash_inventory.quantity_reserved == 1
        # Healthy order still expired after the failures.
        assert (await _order_for(db, healthy_id)).status == OrderStatus.CANCELLED
