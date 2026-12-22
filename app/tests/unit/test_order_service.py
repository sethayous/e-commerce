"""
Unit tests for OrderService.

Tests the full checkout flow, inventory reservation/release,
coupon application, and order cancellation.
"""

from __future__ import annotations

import uuid
from decimal import Decimal
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.database.session import Base
from app.core.exceptions.http import InsufficientStockException, ValidationException
from app.core.security.tokens import hash_password
from app.models import (
    Cart,
    CartItem,
    Category,
    Inventory,
    Product,
    ProductVariant,
    User,
    UserRole,
)
from app.schemas import CheckoutRequest
from app.services.order_service import OrderService

TEST_DB_URL = "sqlite+aiosqlite:///:memory:"


# ── Fixtures ──────────────────────────────────────────────────────────────────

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


# ── Seeding helpers ───────────────────────────────────────────────────────────

async def _seed_user(db, role=UserRole.CUSTOMER) -> User:
    user = User(
        email=f"user_{uuid.uuid4().hex[:8]}@test.com",
        username=uuid.uuid4().hex[:12],
        hashed_password=hash_password("Pass1234"),
        full_name="Test User",
        role=role,
    )
    db.add(user)
    await db.flush()
    return user


async def _seed_product(
    db, vendor_id, stock=50, price=Decimal("19.99")
) -> ProductVariant:
    cat = Category(name=f"Cat-{uuid.uuid4().hex[:4]}", slug=uuid.uuid4().hex[:10])
    db.add(cat)
    await db.flush()

    product = Product(
        vendor_id=vendor_id,
        category_id=cat.id,
        name=f"Product {uuid.uuid4().hex[:6]}",
        slug=uuid.uuid4().hex[:12],
        sku=f"SKU-{uuid.uuid4().hex[:8]}",
        base_price=price,
        is_active=True,
    )
    variant = ProductVariant(
        product=product,
        name="Default",
        sku=f"VAR-{uuid.uuid4().hex[:8]}",
        price_modifier=Decimal("0.00"),
        is_active=True,
    )
    inventory = Inventory(variant=variant, quantity_on_hand=stock)
    db.add_all([product, variant, inventory])
    await db.flush()

    return variant


async def _create_cart_with_item(
    db, user_id, variant: ProductVariant, quantity=1
) -> Cart:
    cart = Cart(user_id=user_id)
    db.add(cart)
    await db.flush()

    item = CartItem(
        cart_id=cart.id,
        variant_id=variant.id,
        quantity=quantity,
        unit_price=variant.product.base_price,
    )
    db.add(item)
    await db.flush()

    return cart


def _checkout_payload(country="US") -> CheckoutRequest:
    return CheckoutRequest(
        shipping_address={
            "full_name": "John Doe",
            "address_line1": "123 Main St",
            "city": "New York",
            "state": "NY",
            "country": country,
            "postal_code": "10001",
        },
        payment_provider="stripe",
    )


# ═════════════════════════════════════════════════════════════════════════════
# Tests
# ═════════════════════════════════════════════════════════════════════════════

class TestCheckoutFlow:
    @pytest.mark.asyncio
    async def test_checkout_creates_order(self, db):
        vendor = await _seed_user(db, UserRole.VENDOR)
        customer = await _seed_user(db)
        product = await _seed_product(db, vendor.id, stock=10)
        await _create_cart_with_item(db, customer.id, product, quantity=2)

        service = OrderService(db)
        order = await service.checkout(customer.id, _checkout_payload())

        assert order.id is not None
        assert order.order_number.startswith("EC-")
        assert order.user_id == customer.id
        assert order.status == "pending"
        assert len(order.items) == 1
        assert order.items[0].quantity == 2

    @pytest.mark.asyncio
    async def test_checkout_computes_subtotal(self, db):
        vendor = await _seed_user(db, UserRole.VENDOR)
        customer = await _seed_user(db)
        product = await _seed_product(db, vendor.id, price=Decimal("25.00"), stock=10)
        await _create_cart_with_item(db, customer.id, product, quantity=3)

        service = OrderService(db)
        order = await service.checkout(customer.id, _checkout_payload())

        # 3 × $25 = $75 subtotal
        assert order.subtotal == Decimal("75.00")
        assert order.total_amount >= order.subtotal  # includes tax/shipping

    @pytest.mark.asyncio
    async def test_checkout_reserves_inventory(self, db):
        from sqlalchemy import select
        vendor = await _seed_user(db, UserRole.VENDOR)
        customer = await _seed_user(db)
        product = await _seed_product(db, vendor.id, stock=10)
        await _create_cart_with_item(db, customer.id, product, quantity=3)

        service = OrderService(db)
        await service.checkout(customer.id, _checkout_payload())

        # Inventory should have 7 available (10 - 3), 3 reserved
        inv_result = await db.execute(
            select(Inventory).where(Inventory.variant_id == product.id)
        )
        inv = inv_result.scalar_one()
        assert inv.quantity_available == 7
        assert inv.quantity_reserved == 3

    @pytest.mark.asyncio
    async def test_checkout_clears_cart(self, db):
        from sqlalchemy import select
        vendor = await _seed_user(db, UserRole.VENDOR)
        customer = await _seed_user(db)
        product = await _seed_product(db, vendor.id, stock=10)
        await _create_cart_with_item(db, customer.id, product, quantity=1)

        service = OrderService(db)
        await service.checkout(customer.id, _checkout_payload())

        # Cart items should be gone
        items_result = await db.execute(
            select(CartItem).join(Cart).where(Cart.user_id == customer.id)
        )
        assert items_result.scalars().all() == []

    @pytest.mark.asyncio
    async def test_checkout_empty_cart_raises(self, db):
        customer = await _seed_user(db)
        service = OrderService(db)
        with pytest.raises(ValidationException) as exc_info:
            await service.checkout(customer.id, _checkout_payload())
        assert "empty" in exc_info.value.detail["message"].lower()

    @pytest.mark.asyncio
    async def test_checkout_insufficient_stock_raises(self, db):
        vendor = await _seed_user(db, UserRole.VENDOR)
        customer = await _seed_user(db)
        product = await _seed_product(db, vendor.id, stock=2)  # only 2 in stock
        await _create_cart_with_item(db, customer.id, product, quantity=5)  # want 5

        service = OrderService(db)
        with pytest.raises(InsufficientStockException) as exc_info:
            await service.checkout(customer.id, _checkout_payload())
        assert "2" in exc_info.value.detail["message"]  # shows available = 2

    @pytest.mark.asyncio
    async def test_checkout_applies_tax_by_country(self, db):
        vendor = await _seed_user(db, UserRole.VENDOR)
        customer = await _seed_user(db)
        product = await _seed_product(db, vendor.id, price=Decimal("100.00"), stock=10)
        await _create_cart_with_item(db, customer.id, product, quantity=1)

        # Cambodia: 10% tax
        kh_payload = _checkout_payload(country="KH")
        service = OrderService(db)
        order = await service.checkout(customer.id, kh_payload)
        assert order.tax_amount == Decimal("10.00")  # 10% of $100


class TestOrderCancellation:
    @pytest.mark.asyncio
    async def test_cancel_pending_order(self, db):
        vendor = await _seed_user(db, UserRole.VENDOR)
        customer = await _seed_user(db)
        product = await _seed_product(db, vendor.id, stock=10)
        await _create_cart_with_item(db, customer.id, product, quantity=2)

        service = OrderService(db)
        order = await service.checkout(customer.id, _checkout_payload())
        cancelled = await service.cancel_order(order.id, customer.id)

        assert cancelled.status == "cancelled"

    @pytest.mark.asyncio
    async def test_cancel_releases_inventory(self, db):
        from sqlalchemy import select
        vendor = await _seed_user(db, UserRole.VENDOR)
        customer = await _seed_user(db)
        product = await _seed_product(db, vendor.id, stock=10)
        await _create_cart_with_item(db, customer.id, product, quantity=3)

        service = OrderService(db)
        order = await service.checkout(customer.id, _checkout_payload())
        await service.cancel_order(order.id, customer.id)

        # Inventory should be fully restored
        inv_result = await db.execute(
            select(Inventory).where(Inventory.variant_id == product.id)
        )
        inv = inv_result.scalar_one()
        assert inv.quantity_available == 10
        assert inv.quantity_reserved == 0

    @pytest.mark.asyncio
    async def test_cancel_nonexistent_order_raises(self, db):
        customer = await _seed_user(db)
        service = OrderService(db)
        with pytest.raises(Exception):  # NotFoundException
            await service.cancel_order(uuid.uuid4(), customer.id)

    @pytest.mark.asyncio
    async def test_cannot_cancel_delivered_order(self, db):
        from sqlalchemy import update
        from app.models import Order, OrderFulfillment, OrderStatus

        vendor = await _seed_user(db, UserRole.VENDOR)
        customer = await _seed_user(db)
        product = await _seed_product(db, vendor.id, stock=10)
        await _create_cart_with_item(db, customer.id, product, quantity=1)

        service = OrderService(db)
        order = await service.checkout(customer.id, _checkout_payload())

        # Force order + fulfillment to delivered
        await db.execute(
            update(Order).where(Order.id == order.id).values(status=OrderStatus.DELIVERED)
        )
        await db.execute(
            update(OrderFulfillment)
            .where(OrderFulfillment.order_id == order.id)
            .values(status=OrderStatus.DELIVERED)
        )
        await db.flush()

        with pytest.raises(ValidationException) as exc_info:
            await service.cancel_order(order.id, customer.id)
        assert "cancel" in exc_info.value.detail["message"].lower()


class TestOrderNumberGeneration:
    @pytest.mark.asyncio
    async def test_order_numbers_are_unique(self, db):
        service = OrderService(db)
        service._orders.order_number_exists = AsyncMock(return_value=False)
        numbers = {await service._new_order_number() for _ in range(100)}
        assert len(numbers) == 100

    @pytest.mark.asyncio
    async def test_order_number_format(self, db):
        service = OrderService(db)
        service._orders.order_number_exists = AsyncMock(return_value=False)
        number = await service._new_order_number()
        parts = number.split("-")
        assert parts[0] == "EC"
        assert len(parts[1]) == 8  # YYYYMMDD
        assert len(parts[2]) == 6  # random suffix

    @pytest.mark.asyncio
    async def test_order_number_retries_on_collision(self, db):
        service = OrderService(db)
        service._orders.order_number_exists = AsyncMock(
            side_effect=[True, True, False]
        )
        number = await service._new_order_number()
        assert number.startswith("EC-")
        assert service._orders.order_number_exists.await_count == 3
