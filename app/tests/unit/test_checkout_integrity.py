"""Checkout validation, idempotency, pricing, and coupon redemption integrity tests."""

from __future__ import annotations

import uuid
from decimal import Decimal
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from pydantic import ValidationError
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.database.session import Base
from app.core.exceptions.http import InsufficientStockException, ValidationException
from app.models import (
    Cart,
    CartItem,
    CouponRedemption,
    Inventory,
    InventoryTransaction,
    Order,
    Payment,
    UserRole,
)
from app.models.enums.order import OrderStatus
from app.models.enums.inventory import InventoryTransactionType
from app.models.enums.payment import PaymentProvider, PaymentStatus
from app.repositories.coupon_repository import CouponRepository
from app.schemas.order import CheckoutRequest, normalize_idempotency_key
from app.services.cart_service import CartService
from app.services.order_service import OrderService
from app.tests.factories import (
    DEFAULT_ADDRESS,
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


async def _count(db, model, *filters) -> int:
    result = await db.execute(select(func.count()).select_from(model).where(*filters))
    return int(result.scalar_one())


async def _inventory_for(db, variant_id) -> Inventory:
    result = await db.execute(
        select(Inventory)
        .where(Inventory.variant_id == variant_id)
        .execution_options(populate_existing=True)
    )
    return result.scalar_one()


class TestCheckoutRequestValidation:
    def test_rejects_unknown_top_level_fields(self):
        with pytest.raises(ValidationError):
            CheckoutRequest(
                shipping_address=dict(DEFAULT_ADDRESS),
                unexpected="value",
            )

    def test_rejects_unknown_address_fields(self):
        address = {**DEFAULT_ADDRESS, "county": "Somewhere"}
        with pytest.raises(ValidationError, match="Unsupported address fields"):
            CheckoutRequest(shipping_address=address)

    def test_trims_and_normalizes_fields(self):
        request = CheckoutRequest(
            shipping_address={
                **DEFAULT_ADDRESS,
                "full_name": "  Jane Buyer  ",
                "address_line2": "  Apt 4  ",
                "phone": " 012345678 ",
                "state": "  NY ",
            },
            coupon_code="  SAVE10  ",
            notes="  Leave at door  ",
            idempotency_key="  checkout-key.1:abc_2  ",
        )

        assert request.shipping_address["full_name"] == "Jane Buyer"
        assert request.shipping_address["address_line2"] == "Apt 4"
        assert request.shipping_address["phone"] == "012345678"
        assert request.shipping_address["state"] == "NY"
        assert request.coupon_code == "SAVE10"
        assert request.notes == "Leave at door"
        assert request.idempotency_key == "checkout-key.1:abc_2"

    def test_blank_optional_fields_become_none_or_are_dropped(self):
        request = CheckoutRequest(
            shipping_address={
                **DEFAULT_ADDRESS,
                "address_line2": "   ",
                "state": "",
                "phone": " ",
            },
            coupon_code="   ",
            notes="   ",
            idempotency_key="   ",
        )

        assert "address_line2" not in request.shipping_address
        assert "state" not in request.shipping_address
        assert "phone" not in request.shipping_address
        assert request.coupon_code is None
        assert request.notes is None
        assert request.idempotency_key is None

    def test_rejects_missing_or_blank_required_address_fields(self):
        for missing in ("full_name", "address_line1", "city", "country", "postal_code"):
            address = dict(DEFAULT_ADDRESS)
            address.pop(missing)
            with pytest.raises(ValidationError):
                CheckoutRequest(shipping_address=address)

        with pytest.raises(ValidationError, match="cannot be empty"):
            CheckoutRequest(
                shipping_address={**DEFAULT_ADDRESS, "address_line1": "   "}
            )

    def test_rejects_oversized_fields(self):
        with pytest.raises(ValidationError, match="cannot exceed 255"):
            CheckoutRequest(
                shipping_address={**DEFAULT_ADDRESS, "address_line1": "x" * 256}
            )
        with pytest.raises(ValidationError, match="cannot exceed 20"):
            CheckoutRequest(
                shipping_address={**DEFAULT_ADDRESS, "postal_code": "1" * 21}
            )
        with pytest.raises(ValidationError):
            CheckoutRequest(
                shipping_address=dict(DEFAULT_ADDRESS), notes="x" * 1001
            )
        with pytest.raises(ValidationError):
            CheckoutRequest(
                shipping_address=dict(DEFAULT_ADDRESS), coupon_code="x" * 51
            )

    @pytest.mark.parametrize(
        "key",
        [
            "has space",
            "slash/key",
            "semi;colon",
            "x" * 129,
            "emoji😀",
        ],
    )
    def test_rejects_invalid_idempotency_keys(self, key):
        with pytest.raises(ValidationError):
            CheckoutRequest(
                shipping_address=dict(DEFAULT_ADDRESS),
                idempotency_key=key,
            )

    def test_accepts_supported_idempotency_key_characters(self):
        request = CheckoutRequest(
            shipping_address=dict(DEFAULT_ADDRESS),
            idempotency_key="A.b_c:d-1",
        )
        assert request.idempotency_key == "A.b_c:d-1"
        assert normalize_idempotency_key("  key  ") == "key"
        assert normalize_idempotency_key("   ") is None
        assert normalize_idempotency_key(None) is None


class TestCheckoutPricingAndIntegrity:
    @pytest.mark.asyncio
    async def test_server_prices_items_and_ignores_tampered_cart_price(self, db):
        vendor = await seed_user(db, role=UserRole.VENDOR)
        customer = await seed_user(db)
        variant = await seed_variant(db, vendor.id, price=Decimal("19.99"), stock=10)
        await add_to_cart(
            db, customer.id, variant, quantity=2, unit_price=Decimal("0.01")
        )

        order = await OrderService(db).checkout(customer.id, checkout_payload())

        assert order.subtotal == Decimal("39.98")
        assert order.items[0].unit_price == Decimal("19.99")
        assert order.items[0].total_price == Decimal("39.98")

    @pytest.mark.asyncio
    async def test_rejects_cart_quantity_above_maximum_without_reserving(self, db):
        vendor = await seed_user(db, role=UserRole.VENDOR)
        customer = await seed_user(db)
        variant = await seed_variant(db, vendor.id, stock=200)
        await add_to_cart(db, customer.id, variant, quantity=101)

        with pytest.raises(ValidationException, match="between 1 and 100"):
            await OrderService(db).checkout(customer.id, checkout_payload())

        inventory = await db.get(Inventory, variant.inventory.id)
        assert inventory.quantity_reserved == 0
        assert await _count(db, Order, Order.user_id == customer.id) == 0

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("variant_active", "product_active"),
        [(False, True), (True, False)],
    )
    async def test_rejects_inactive_variant_or_product(
        self, db, variant_active, product_active
    ):
        vendor = await seed_user(db, role=UserRole.VENDOR)
        customer = await seed_user(db)
        variant = await seed_variant(
            db,
            vendor.id,
            stock=10,
            variant_is_active=variant_active,
            product_is_active=product_active,
        )
        await add_to_cart(db, customer.id, variant, quantity=1)

        with pytest.raises(ValidationException, match="no longer available"):
            await OrderService(db).checkout(customer.id, checkout_payload())

        inventory = await db.get(Inventory, variant.inventory.id)
        assert inventory.quantity_reserved == 0

    @pytest.mark.asyncio
    async def test_rejects_negative_effective_variant_price(self, db):
        vendor = await seed_user(db, role=UserRole.VENDOR)
        customer = await seed_user(db)
        variant = await seed_variant(
            db,
            vendor.id,
            price=Decimal("10.00"),
            price_modifier=Decimal("-20.00"),
            stock=10,
        )
        await add_to_cart(db, customer.id, variant, quantity=1)

        with pytest.raises(ValidationException, match="negative"):
            await OrderService(db).checkout(customer.id, checkout_payload())

        inventory = await db.get(Inventory, variant.inventory.id)
        assert inventory.quantity_reserved == 0

    @pytest.mark.asyncio
    async def test_multi_vendor_order_totals_match_allocated_fulfillments(self, db):
        vendor_a = await seed_user(db, role=UserRole.VENDOR)
        vendor_b = await seed_user(db, role=UserRole.VENDOR)
        customer = await seed_user(db)
        variant_a = await seed_variant(
            db, vendor_a.id, price=Decimal("10.01"), stock=10
        )
        variant_b = await seed_variant(
            db, vendor_b.id, price=Decimal("10.02"), stock=10
        )
        await add_to_cart(db, customer.id, variant_a, quantity=1)
        await add_to_cart(db, customer.id, variant_b, quantity=1)
        coupon = await seed_coupon(
            db,
            code="MULTI10",
            discount_type="percentage",
            discount_value=Decimal("10.00"),
            max_uses=5,
        )

        order = await OrderService(db).checkout(
            customer.id,
            checkout_payload(
                shipping_address={**DEFAULT_ADDRESS, "country": "KH"},
                coupon_code="MULTI10",
            ),
        )

        assert order.subtotal == Decimal("20.03")
        assert order.discount_amount == Decimal("2.00")
        assert order.tax_amount == Decimal("1.80")
        assert order.shipping_amount == Decimal("15.00")
        assert order.total_amount == Decimal("34.83")
        assert len(order.fulfillments) == 2
        assert sum(
            (fulfillment.total_amount for fulfillment in order.fulfillments),
            Decimal("0.00"),
        ) == order.total_amount
        assert all(fulfillment.total_amount >= 0 for fulfillment in order.fulfillments)

        await db.refresh(coupon)
        assert coupon.current_uses == 1
        assert await _count(db, CouponRedemption, CouponRedemption.order_id == order.id) == 1

    @pytest.mark.asyncio
    async def test_failed_item_reservation_rolls_back_earlier_reservations(self, db):
        vendor = await seed_user(db, role=UserRole.VENDOR)
        customer = await seed_user(db)
        variant_one = await seed_variant(db, vendor.id, stock=10)
        variant_two = await seed_variant(db, vendor.id, stock=10)
        # The service processes cart lines sorted by variant id. Make the
        # first-sorted line succeed and the second-sorted line fail on stock.
        ordered = sorted([variant_one, variant_two], key=lambda item: str(item.id))
        first, second = ordered
        await db.execute(
            update(Inventory)
            .where(Inventory.variant_id == first.id)
            .values(quantity_on_hand=5)
        )
        await db.execute(
            update(Inventory)
            .where(Inventory.variant_id == second.id)
            .values(quantity_on_hand=1)
        )
        await add_to_cart(db, customer.id, variant_one, quantity=2)
        await add_to_cart(db, customer.id, variant_two, quantity=2)

        with pytest.raises(InsufficientStockException):
            await OrderService(db).checkout(customer.id, checkout_payload())

        for variant in (first, second):
            row = await db.execute(
                select(Inventory)
                .where(Inventory.variant_id == variant.id)
                .execution_options(populate_existing=True)
            )
            assert row.scalar_one().quantity_reserved == 0
        assert await _count(db, Order, Order.user_id == customer.id) == 0
        assert (
            await db.execute(
                select(CartItem)
                .join(Cart)
                .where(Cart.user_id == customer.id)
            )
        ).scalars().all() != []

    @pytest.mark.asyncio
    async def test_coupon_consumption_failure_rolls_back_reservations(self, db, monkeypatch):
        vendor = await seed_user(db, role=UserRole.VENDOR)
        customer = await seed_user(db)
        variant = await seed_variant(db, vendor.id, stock=10)
        await add_to_cart(db, customer.id, variant, quantity=2)
        coupon = await seed_coupon(db, code="RACE10", max_uses=5)
        monkeypatch.setattr(
            CouponRepository,
            "increment_usage",
            AsyncMock(return_value=False),
        )

        with pytest.raises(ValidationException, match="became unavailable"):
            await OrderService(db).checkout(
                customer.id, checkout_payload(coupon_code=coupon.code)
            )

        row = await db.execute(
            select(Inventory)
            .where(Inventory.variant_id == variant.id)
            .execution_options(populate_existing=True)
        )
        assert row.scalar_one().quantity_reserved == 0
        assert await _count(db, Order, Order.user_id == customer.id) == 0
        assert await _count(db, CouponRedemption, CouponRedemption.coupon_id == coupon.id) == 0
        await db.refresh(coupon)
        assert coupon.current_uses == 0
        assert (
            await db.execute(
                select(CartItem)
                .join(Cart)
                .where(Cart.user_id == customer.id)
            )
        ).scalars().all() != []


class TestCheckoutIdempotency:
    @pytest.mark.asyncio
    async def test_replays_existing_order_and_does_not_double_reserve_or_redeem(self, db):
        vendor = await seed_user(db, role=UserRole.VENDOR)
        customer = await seed_user(db)
        variant = await seed_variant(db, vendor.id, stock=10)
        await add_to_cart(db, customer.id, variant, quantity=2)
        coupon = await seed_coupon(db, code="IDEM10", max_uses=5)
        payload = checkout_payload(
            coupon_code=coupon.code,
            idempotency_key="checkout-replay-1",
        )

        service = OrderService(db)
        first = await service.checkout(customer.id, payload)
        second = await service.checkout(customer.id, payload)

        assert second.id == first.id
        assert await _count(db, Order, Order.user_id == customer.id) == 1
        inventory = await db.get(Inventory, variant.inventory.id)
        assert inventory.quantity_reserved == 2
        await db.refresh(coupon)
        assert coupon.current_uses == 1
        assert await _count(db, CouponRedemption, CouponRedemption.order_id == first.id) == 1

    @pytest.mark.asyncio
    async def test_accepts_header_idempotency_key_and_payload_key_match(self, db):
        vendor = await seed_user(db, role=UserRole.VENDOR)
        customer = await seed_user(db)
        variant = await seed_variant(db, vendor.id, stock=10)
        await add_to_cart(db, customer.id, variant, quantity=1)
        service = OrderService(db)

        first = await service.checkout(
            customer.id,
            checkout_payload(),
            idempotency_key="header-key-1",
        )
        replay = await service.checkout(
            customer.id,
            checkout_payload(idempotency_key="header-key-1"),
            idempotency_key="  header-key-1  ",
        )

        assert replay.id == first.id
        assert await _count(db, Order, Order.user_id == customer.id) == 1

    @pytest.mark.asyncio
    async def test_mismatched_header_and_payload_keys_are_rejected_before_mutation(self, db):
        vendor = await seed_user(db, role=UserRole.VENDOR)
        customer = await seed_user(db)
        variant = await seed_variant(db, vendor.id, stock=10)
        await add_to_cart(db, customer.id, variant, quantity=2)

        with pytest.raises(ValidationException, match="does not match"):
            await OrderService(db).checkout(
                customer.id,
                checkout_payload(idempotency_key="payload-key"),
                idempotency_key="header-key",
            )

        assert await _count(db, Order, Order.user_id == customer.id) == 0
        inventory = await db.get(Inventory, variant.inventory.id)
        assert inventory.quantity_reserved == 0
        assert (
            await db.execute(
                select(CartItem)
                .join(Cart)
                .where(Cart.user_id == customer.id)
            )
        ).scalars().all() != []

    @pytest.mark.asyncio
    async def test_invalid_header_key_is_rejected_before_mutation(self, db):
        vendor = await seed_user(db, role=UserRole.VENDOR)
        customer = await seed_user(db)
        variant = await seed_variant(db, vendor.id, stock=10)
        await add_to_cart(db, customer.id, variant, quantity=1)

        with pytest.raises(ValidationException, match="idempotency_key"):
            await OrderService(db).checkout(
                customer.id,
                checkout_payload(),
                idempotency_key="bad key/with spaces",
            )

        assert await _count(db, Order, Order.user_id == customer.id) == 0
        inventory = await db.get(Inventory, variant.inventory.id)
        assert inventory.quantity_reserved == 0

    @pytest.mark.asyncio
    async def test_idempotency_key_is_scoped_per_user(self, db):
        vendor = await seed_user(db, role=UserRole.VENDOR)
        customer_a = await seed_user(db)
        customer_b = await seed_user(db)
        variant = await seed_variant(db, vendor.id, stock=10)
        await add_to_cart(db, customer_a.id, variant, quantity=1)
        await add_to_cart(db, customer_b.id, variant, quantity=1)
        payload = checkout_payload(idempotency_key="shared-key")

        service = OrderService(db)
        order_a = await service.checkout(customer_a.id, payload)
        order_b = await service.checkout(customer_b.id, payload)

        assert order_a.id != order_b.id
        assert order_a.user_id == customer_a.id
        assert order_b.user_id == customer_b.id
        replay_a = await service.checkout(customer_a.id, payload)
        assert replay_a.id == order_a.id

    @pytest.mark.asyncio
    async def test_failed_checkout_does_not_consume_key_and_retry_succeeds(self, db):
        vendor = await seed_user(db, role=UserRole.VENDOR)
        customer = await seed_user(db)
        variant = await seed_variant(db, vendor.id, stock=2)
        await add_to_cart(db, customer.id, variant, quantity=5)
        payload = checkout_payload(idempotency_key="retry-after-failure")
        service = OrderService(db)

        with pytest.raises(InsufficientStockException):
            await service.checkout(customer.id, payload)
        assert await _count(db, Order, Order.user_id == customer.id) == 0

        await db.execute(
            update(Inventory)
            .where(Inventory.variant_id == variant.id)
            .values(quantity_on_hand=10)
        )
        order = await service.checkout(customer.id, payload)

        assert order.idempotency_key == "retry-after-failure"
        assert await _count(db, Order, Order.user_id == customer.id) == 1
        row = await db.execute(
            select(Inventory)
            .where(Inventory.variant_id == variant.id)
            .execution_options(populate_existing=True)
        )
        assert row.scalar_one().quantity_reserved == 5

    @pytest.mark.asyncio
    async def test_unique_conflict_replays_existing_order(self, db, monkeypatch):
        customer = await seed_user(db)
        existing = Order(
            order_number=f"EC-TEST-{uuid.uuid4().hex[:6].upper()}",
            user_id=customer.id,
            status=OrderStatus.PENDING,
            subtotal=Decimal("10.00"),
            total_amount=Decimal("10.00"),
            shipping_address=dict(DEFAULT_ADDRESS),
            idempotency_key="race-key",
        )
        db.add(existing)
        await db.flush()

        service = OrderService(db)
        monkeypatch.setattr(
            service._orders,
            "get_by_user_idempotency_key",
            AsyncMock(side_effect=[None, existing]),
        )
        monkeypatch.setattr(
            service,
            "_perform_checkout",
            AsyncMock(
                side_effect=IntegrityError(
                    "INSERT INTO orders", {}, Exception("duplicate key")
                )
            ),
        )

        result = await service.checkout(
            customer.id, checkout_payload(idempotency_key="race-key")
        )

        assert result.id == existing.id

    @pytest.mark.asyncio
    async def test_validation_conflict_replays_existing_order(self, db, monkeypatch):
        customer = await seed_user(db)
        existing = Order(
            order_number=f"EC-TEST-{uuid.uuid4().hex[:6].upper()}",
            user_id=customer.id,
            status=OrderStatus.PENDING,
            subtotal=Decimal("10.00"),
            total_amount=Decimal("10.00"),
            shipping_address=dict(DEFAULT_ADDRESS),
            idempotency_key="race-validation-key",
        )
        db.add(existing)
        await db.flush()

        service = OrderService(db)
        monkeypatch.setattr(
            service._orders,
            "get_by_user_idempotency_key",
            AsyncMock(side_effect=[None, existing]),
        )
        monkeypatch.setattr(
            service,
            "_perform_checkout",
            AsyncMock(side_effect=ValidationException("coupon unavailable")),
        )

        result = await service.checkout(
            customer.id,
            checkout_payload(idempotency_key="race-validation-key"),
        )

        assert result.id == existing.id

    @pytest.mark.asyncio
    async def test_integrity_conflict_without_replay_returns_validation_error(
        self, db, monkeypatch
    ):
        vendor = await seed_user(db, role=UserRole.VENDOR)
        customer = await seed_user(db)
        variant = await seed_variant(db, vendor.id, stock=10)
        await add_to_cart(db, customer.id, variant, quantity=1)
        service = OrderService(db)
        monkeypatch.setattr(
            service,
            "_perform_checkout",
            AsyncMock(
                side_effect=IntegrityError(
                    "INSERT INTO orders", {}, Exception("duplicate key")
                )
            ),
        )

        with pytest.raises(ValidationException, match="Checkout conflicted"):
            await service.checkout(
                customer.id, checkout_payload(idempotency_key="conflict-key")
            )

    @pytest.mark.asyncio
    async def test_checkout_without_key_allows_multiple_orders(self, db):
        vendor = await seed_user(db, role=UserRole.VENDOR)
        customer = await seed_user(db)
        variant = await seed_variant(db, vendor.id, stock=10)
        service = OrderService(db)

        await add_to_cart(db, customer.id, variant, quantity=1)
        first = await service.checkout(customer.id, checkout_payload())
        await add_to_cart(db, customer.id, variant, quantity=1)
        second = await service.checkout(customer.id, checkout_payload())

        assert first.id != second.id
        assert first.idempotency_key is None
        assert second.idempotency_key is None
        assert await _count(db, Order, Order.user_id == customer.id) == 2


class TestCouponRedemptionIntegrity:
    @pytest.mark.asyncio
    async def test_per_user_limit_is_enforced_and_rolls_back_second_checkout(self, db):
        vendor = await seed_user(db, role=UserRole.VENDOR)
        customer = await seed_user(db)
        other_customer = await seed_user(db)
        variant = await seed_variant(db, vendor.id, stock=10)
        coupon = await seed_coupon(
            db,
            code="ONCE",
            usage_limit_per_user=1,
            max_uses=5,
        )
        service = OrderService(db)

        await add_to_cart(db, customer.id, variant, quantity=1)
        first = await service.checkout(
            customer.id, checkout_payload(coupon_code="ONCE")
        )

        await add_to_cart(db, customer.id, variant, quantity=1)
        with pytest.raises(ValidationException, match="usage limit for this customer"):
            await service.checkout(customer.id, checkout_payload(coupon_code="ONCE"))

        assert await _count(db, Order, Order.user_id == customer.id) == 1
        inventory = await _inventory_for(db, variant.id)
        assert inventory.quantity_reserved == 1
        await db.refresh(coupon)
        assert coupon.current_uses == 1
        assert await _count(db, CouponRedemption, CouponRedemption.coupon_id == coupon.id) == 1
        assert (
            await db.execute(
                select(CartItem)
                .join(Cart)
                .where(Cart.user_id == customer.id)
            )
        ).scalars().all() != []

        await add_to_cart(db, other_customer.id, variant, quantity=1)
        other_order = await service.checkout(
            other_customer.id, checkout_payload(coupon_code="ONCE")
        )
        assert other_order.discount_amount > 0
        await db.refresh(coupon)
        assert coupon.current_uses == 2
        assert await _count(db, CouponRedemption, CouponRedemption.coupon_id == coupon.id) == 2
        assert first.discount_amount == other_order.discount_amount

    @pytest.mark.asyncio
    async def test_cart_apply_coupon_respects_per_user_limit(self, db):
        vendor = await seed_user(db, role=UserRole.VENDOR)
        customer = await seed_user(db)
        variant = await seed_variant(db, vendor.id, stock=10)
        coupon = await seed_coupon(
            db,
            code="CARTONCE",
            usage_limit_per_user=1,
            max_uses=5,
        )

        await add_to_cart(db, customer.id, variant, quantity=1)
        await OrderService(db).checkout(
            customer.id, checkout_payload(coupon_code=coupon.code)
        )
        await add_to_cart(db, customer.id, variant, quantity=1)

        with pytest.raises(ValidationException, match="usage limit for this customer"):
            await CartService(db).apply_coupon(customer.id, coupon.code)

        cart = (
            await db.execute(select(Cart).where(Cart.user_id == customer.id))
        ).scalar_one()
        assert cart.coupon_id is None

    @pytest.mark.asyncio
    async def test_coupon_repository_increment_and_decrement_are_guarded(self, db):
        coupon = await seed_coupon(
            db,
            code="ATOMIC",
            max_uses=1,
            current_uses=0,
        )
        repository = CouponRepository(db)

        assert await repository.increment_usage(coupon.id) is True
        await db.refresh(coupon)
        assert coupon.current_uses == 1
        assert await repository.increment_usage(coupon.id) is False
        await db.refresh(coupon)
        assert coupon.current_uses == 1

        assert await repository.decrement_usage(coupon.id) is True
        await db.refresh(coupon)
        assert coupon.current_uses == 0
        assert await repository.decrement_usage(coupon.id) is False
        await db.refresh(coupon)
        assert coupon.current_uses == 0

    @pytest.mark.asyncio
    async def test_global_max_uses_race_rolls_back_losing_checkout(self, db):
        vendor = await seed_user(db, role=UserRole.VENDOR)
        customer_a = await seed_user(db)
        customer_b = await seed_user(db)
        variant = await seed_variant(db, vendor.id, stock=10)
        coupon = await seed_coupon(db, code="LASTONE", max_uses=1)
        service = OrderService(db)

        await add_to_cart(db, customer_a.id, variant, quantity=1)
        await service.checkout(customer_a.id, checkout_payload(coupon_code="LASTONE"))

        await add_to_cart(db, customer_b.id, variant, quantity=2)
        with pytest.raises(ValidationException, match="invalid or unavailable"):
            await service.checkout(customer_b.id, checkout_payload(coupon_code="LASTONE"))

        assert await _count(db, Order, Order.user_id == customer_b.id) == 0
        inventory = await _inventory_for(db, variant.id)
        assert inventory.quantity_reserved == 1
        await db.refresh(coupon)
        assert coupon.current_uses == 1
        assert await _count(db, CouponRedemption, CouponRedemption.coupon_id == coupon.id) == 1

    @pytest.mark.asyncio
    async def test_redemption_repository_rejects_duplicate_coupon_order(self, db):
        vendor = await seed_user(db, role=UserRole.VENDOR)
        customer = await seed_user(db)
        variant = await seed_variant(db, vendor.id, stock=10)
        await add_to_cart(db, customer.id, variant, quantity=1)
        coupon = await seed_coupon(db, code="DUPREDEEM", max_uses=5)
        order = await OrderService(db).checkout(
            customer.id, checkout_payload(coupon_code="DUPREDEEM")
        )
        duplicate = CouponRedemption(
            coupon_id=coupon.id,
            user_id=customer.id,
            order_id=order.id,
        )
        db.add(duplicate)
        with pytest.raises(IntegrityError):
            async with db.begin_nested():
                await db.flush()

    @pytest.mark.asyncio
    async def test_cancel_restores_redemption_and_usage_exactly_once(self, db):
        vendor = await seed_user(db, role=UserRole.VENDOR)
        customer = await seed_user(db)
        variant = await seed_variant(db, vendor.id, stock=10)
        coupon = await seed_coupon(
            db,
            code="CANCELME",
            usage_limit_per_user=1,
            max_uses=2,
        )
        service = OrderService(db)
        await add_to_cart(db, customer.id, variant, quantity=1)
        order = await service.checkout(
            customer.id, checkout_payload(coupon_code="CANCELME")
        )
        await db.refresh(coupon)
        assert coupon.current_uses == 1

        cancelled = await service.cancel_order(order.id, customer.id)
        assert cancelled.status == OrderStatus.CANCELLED
        await db.refresh(coupon)
        assert coupon.current_uses == 0
        assert await _count(db, CouponRedemption, CouponRedemption.order_id == order.id) == 0

        again = await service.cancel_order(order.id, customer.id)
        assert again.status == OrderStatus.CANCELLED
        await db.refresh(coupon)
        assert coupon.current_uses == 0
        assert await _count(db, CouponRedemption, CouponRedemption.order_id == order.id) == 0

        await add_to_cart(db, customer.id, variant, quantity=1)
        reordered = await service.checkout(
            customer.id, checkout_payload(coupon_code="CANCELME")
        )
        assert reordered.discount_amount > 0
        await db.refresh(coupon)
        assert coupon.current_uses == 1
        assert (
            await _count(
                db, CouponRedemption, CouponRedemption.order_id == reordered.id
            )
            == 1
        )

    @pytest.mark.asyncio
    async def test_full_refund_restores_inventory_and_coupon_once(self, db):
        vendor = await seed_user(db, role=UserRole.VENDOR)
        customer = await seed_user(db)
        admin = await seed_user(db, role=UserRole.ADMIN)
        variant = await seed_variant(db, vendor.id, stock=10, price=Decimal("25.00"))
        coupon = await seed_coupon(
            db,
            code="REFUNDME",
            usage_limit_per_user=1,
            max_uses=5,
        )
        service = OrderService(db)
        await add_to_cart(db, customer.id, variant, quantity=2)
        order = await service.checkout(
            customer.id, checkout_payload(coupon_code="REFUNDME")
        )
        payment = Payment(
            order=order,
            provider=PaymentProvider.STRIPE,
            provider_payment_id="cs_refund_restore",
            amount=order.total_amount,
            currency="USD",
            status=PaymentStatus.SUCCEEDED,
            refunded_amount=Decimal("0.00"),
        )
        db.add(payment)
        await db.flush()
        await service.confirm_order(order.id, performed_by=admin.id)

        inventory = await db.get(Inventory, variant.inventory.id)
        assert inventory.quantity_on_hand == 8
        assert inventory.quantity_reserved == 0
        await db.refresh(coupon)
        assert coupon.current_uses == 1

        refunded = await service.apply_full_refund_payment(
            order.id, performed_by=admin.id
        )
        assert refunded.status == OrderStatus.REFUNDED
        assert all(
            fulfillment.status == OrderStatus.REFUNDED
            and fulfillment.payment_status == PaymentStatus.REFUNDED
            for fulfillment in refunded.fulfillments
        )
        await db.refresh(inventory)
        assert inventory.quantity_on_hand == 10
        assert inventory.quantity_reserved == 0
        await db.refresh(coupon)
        assert coupon.current_uses == 0
        assert await _count(db, CouponRedemption, CouponRedemption.order_id == order.id) == 0
        restore_tx = (
            await db.execute(
                select(InventoryTransaction).where(
                    InventoryTransaction.inventory_id == inventory.id,
                    InventoryTransaction.transaction_type
                    == InventoryTransactionType.CANCELLED_ORDER,
                )
            )
        ).scalars().all()
        assert len(restore_tx) == 1
        assert restore_tx[0].performed_by == admin.id

        await service.apply_full_refund_payment(order.id, performed_by=admin.id)
        await db.refresh(inventory)
        await db.refresh(coupon)
        assert inventory.quantity_on_hand == 10
        assert coupon.current_uses == 0

    @pytest.mark.asyncio
    async def test_full_refund_of_cancelled_order_does_not_restore_twice(self, db):
        vendor = await seed_user(db, role=UserRole.VENDOR)
        customer = await seed_user(db)
        variant = await seed_variant(db, vendor.id, stock=10)
        coupon = await seed_coupon(db, code="CANCELREFUND", max_uses=5)
        service = OrderService(db)
        await add_to_cart(db, customer.id, variant, quantity=2)
        order = await service.checkout(
            customer.id, checkout_payload(coupon_code="CANCELREFUND")
        )
        await service.cancel_order(order.id, customer.id)
        inventory = await db.get(Inventory, variant.inventory.id)
        assert inventory.quantity_on_hand == 10
        assert inventory.quantity_reserved == 0
        await db.refresh(coupon)
        assert coupon.current_uses == 0

        refunded = await service.apply_full_refund_payment(order.id)
        assert refunded.status == OrderStatus.REFUNDED
        await db.refresh(inventory)
        await db.refresh(coupon)
        assert inventory.quantity_on_hand == 10
        assert inventory.quantity_reserved == 0
        assert coupon.current_uses == 0
        assert await _count(db, CouponRedemption, CouponRedemption.order_id == order.id) == 0

    @pytest.mark.asyncio
    async def test_partial_refund_keeps_order_coupon_and_inventory(self, db):
        vendor = await seed_user(db, role=UserRole.VENDOR)
        customer = await seed_user(db)
        variant = await seed_variant(db, vendor.id, stock=10, price=Decimal("30.00"))
        coupon = await seed_coupon(db, code="PARTIALREFUND", max_uses=5)
        service = OrderService(db)
        await add_to_cart(db, customer.id, variant, quantity=1)
        order = await service.checkout(
            customer.id, checkout_payload(coupon_code="PARTIALREFUND")
        )
        payment = Payment(
            order=order,
            provider=PaymentProvider.STRIPE,
            provider_payment_id="cs_partial_refund",
            amount=order.total_amount,
            currency="USD",
            status=PaymentStatus.SUCCEEDED,
            refunded_amount=Decimal("0.00"),
        )
        db.add(payment)
        await db.flush()
        await service.confirm_order(order.id)

        updated = await service.apply_partial_refund_payment(order.id)

        assert updated.status == OrderStatus.CONFIRMED
        assert updated.fulfillments[0].status == OrderStatus.CONFIRMED
        assert (
            updated.fulfillments[0].payment_status
            == PaymentStatus.PARTIALLY_REFUNDED
        )
        inventory = await db.get(Inventory, variant.inventory.id)
        assert inventory.quantity_on_hand == 9
        await db.refresh(coupon)
        assert coupon.current_uses == 1
        assert await _count(db, CouponRedemption, CouponRedemption.order_id == order.id) == 1
