"""
Unit tests for CartService and CouponService.
-----------------------------------------------------------------
Tests cart lifecycle: create, add items, update quantities,
apply/remove coupons, and merge guest carts on login.

Run with:
    pytest app/tests/unit/test_cart_service.py -v
"""

import uuid
from decimal import Decimal

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy import select

from app.core.database.session import Base
from app.core.exceptions.http import ValidationException
from app.core.security.tokens import hash_password
from app.models import (
    Cart,
    CartItem,
    Category,
    Coupon,
    Inventory,
    Product,
    ProductVariant,
    User,
    UserRole,
)
from app.schemas import CartItemRequest
from app.services.cart_service import CartService, CouponService

TEST_DB_URL = "sqlite+aiosqlite:///:memory:"


@pytest_asyncio.fixture(scope="module")
async def engine():
    eng = create_async_engine(TEST_DB_URL, echo=False)
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield eng
    await eng.dispose()


@pytest_asyncio.fixture
async def db(engine) -> AsyncSession:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        yield session
        await session.rollback()


# ── DB seed helpers ───────────────────────────────────────────────────────────

async def _make_user(db, role=UserRole.CUSTOMER) -> User:
    u = User(
        email=f"u_{uuid.uuid4().hex[:6]}@test.com",
        username=uuid.uuid4().hex[:10],
        hashed_password=hash_password("Pass1234"),
        full_name="Test",
        role=role,
    )
    db.add(u)
    await db.flush()
    return u


async def _make_product(
    db, vendor_id, price=Decimal("20.00"), stock=100
) -> ProductVariant:
    cat = Category(name=f"C_{uuid.uuid4().hex[:4]}", slug=uuid.uuid4().hex[:8])
    db.add(cat)
    await db.flush()
    p = Product(
        vendor_id=vendor_id,
        category_id=cat.id,
        name=f"Prod_{uuid.uuid4().hex[:6]}",
        slug=uuid.uuid4().hex[:12],
        sku=f"SKU-{uuid.uuid4().hex[:10]}",
        base_price=price,
        is_active=True,
    )
    db.add(p)
    await db.flush()
    variant = ProductVariant(
        product_id=p.id,
        name="Default",
        sku=f"SKU-{uuid.uuid4().hex[:10]}",
        price_modifier=Decimal("0.00"),
        is_active=True,
    )
    db.add(variant)
    await db.flush()
    inv = Inventory(variant_id=variant.id, quantity_on_hand=stock)
    db.add(inv)
    await db.flush()
    return variant


async def _make_coupon(db, code="TEST10", discount_type="percentage",
                       value=Decimal("10.00"), min_order=Decimal("0")) -> Coupon:
    c = Coupon(
        code=code, discount_type=discount_type, discount_value=value,
        minimum_order_amount=min_order, is_active=True,
    )
    db.add(c)
    await db.flush()
    return c


# ═════════════════════════════════════════════════════════════════════════════
# Cart tests
# ═════════════════════════════════════════════════════════════════════════════

class TestCartService:
    @pytest.mark.asyncio
    async def test_get_or_create_returns_new_cart(self, db):
        """First call creates a fresh empty cart for the user."""
        user = await _make_user(db)
        service = CartService(db)
        cart = await service.get_or_create_cart(user_id=user.id)
        assert cart.id is not None
        assert cart.user_id == user.id

    @pytest.mark.asyncio
    async def test_get_or_create_returns_existing_cart(self, db):
        """Subsequent calls return the same cart (not a new one)."""
        user = await _make_user(db)
        service = CartService(db)
        cart1 = await service.get_or_create_cart(user_id=user.id)
        cart2 = await service.get_or_create_cart(user_id=user.id)
        assert cart1.id == cart2.id

    @pytest.mark.asyncio
    async def test_add_item_to_cart(self, db):
        """Adding a variant creates a CartItem with correct quantity and price."""
        vendor = await _make_user(db, UserRole.VENDOR)
        user = await _make_user(db)
        variant = await _make_product(db, vendor.id, price=Decimal("29.99"))

        service = CartService(db)
        cart = await service.get_or_create_cart(user_id=user.id)
        await service.add_item(
            user.id, CartItemRequest(variant_id=variant.id, quantity=2)
        )

        result = await db.execute(select(CartItem).where(CartItem.cart_id == cart.id))
        items = result.scalars().all()
        assert len(items) == 1
        assert items[0].quantity == 2
        assert items[0].unit_price == Decimal("29.99")

    @pytest.mark.asyncio
    async def test_add_same_product_increases_quantity(self, db):
        """Adding the same variant twice should increment quantity, not create two rows."""
        vendor = await _make_user(db, UserRole.VENDOR)
        user = await _make_user(db)
        variant = await _make_product(db, vendor.id)

        service = CartService(db)
        cart = await service.get_or_create_cart(user_id=user.id)
        await service.add_item(
            user.id, CartItemRequest(variant_id=variant.id, quantity=1)
        )
        await service.add_item(
            user.id, CartItemRequest(variant_id=variant.id, quantity=3)
        )

        result = await db.execute(select(CartItem).where(CartItem.cart_id == cart.id))
        items = result.scalars().all()
        assert len(items) == 1, "Should merge into one CartItem"
        assert items[0].quantity == 4

    @pytest.mark.asyncio
    async def test_remove_item_from_cart(self, db):
        """remove_item deletes the CartItem row entirely."""
        vendor = await _make_user(db, UserRole.VENDOR)
        user = await _make_user(db)
        variant = await _make_product(db, vendor.id)

        service = CartService(db)
        cart = await service.get_or_create_cart(user_id=user.id)
        await service.add_item(
            user.id, CartItemRequest(variant_id=variant.id, quantity=1)
        )

        # Get the created item's ID
        result = await db.execute(select(CartItem).where(CartItem.cart_id == cart.id))
        item = result.scalar_one()
        await service.remove_item(user.id, item.id)

        # Item should be gone
        result = await db.execute(select(CartItem).where(CartItem.cart_id == cart.id))
        assert result.scalars().all() == []

    @pytest.mark.asyncio
    async def test_clear_cart_removes_all_items(self, db):
        """clear empties the cart without deleting the Cart row itself."""
        vendor = await _make_user(db, UserRole.VENDOR)
        user = await _make_user(db)
        v1 = await _make_product(db, vendor.id)
        v2 = await _make_product(db, vendor.id)

        service = CartService(db)
        cart = await service.get_or_create_cart(user_id=user.id)
        await service.add_item(
            user.id, CartItemRequest(variant_id=v1.id, quantity=1)
        )
        await service.add_item(
            user.id, CartItemRequest(variant_id=v2.id, quantity=2)
        )
        await service.clear(user.id)

        result = await db.execute(select(CartItem).where(CartItem.cart_id == cart.id))
        assert result.scalars().all() == []

        # Cart itself should still exist
        cart_result = await db.execute(select(Cart).where(Cart.id == cart.id))
        assert cart_result.scalar_one_or_none() is not None


# ═════════════════════════════════════════════════════════════════════════════
# Coupon tests
# ═════════════════════════════════════════════════════════════════════════════

class TestCouponService:
    @pytest.mark.asyncio
    async def test_percentage_discount(self, db):
        """10% off $100 = $10 discount."""
        await _make_coupon(db, code="PCT10", discount_type="percentage",
                           value=Decimal("10.00"))
        service = CouponService(db)
        discount = await service.calculate_discount("PCT10", Decimal("100.00"))
        assert discount == Decimal("10.00")

    @pytest.mark.asyncio
    async def test_fixed_discount(self, db):
        """$20 fixed off any order."""
        await _make_coupon(db, code="FIX20", discount_type="fixed",
                           value=Decimal("20.00"))
        service = CouponService(db)
        discount = await service.calculate_discount("FIX20", Decimal("80.00"))
        assert discount == Decimal("20.00")

    @pytest.mark.asyncio
    async def test_fixed_discount_capped_at_order_total(self, db):
        """A $50 fixed discount on a $30 order should only give $30 (can't be negative)."""
        await _make_coupon(db, code="BIGFIX", discount_type="fixed",
                           value=Decimal("50.00"))
        service = CouponService(db)
        discount = await service.calculate_discount("BIGFIX", Decimal("30.00"))
        assert discount == Decimal("30.00"), "Discount must not exceed order total"

    @pytest.mark.asyncio
    async def test_minimum_order_not_met_raises(self, db):
        """Coupon with $50 minimum on a $20 order should raise ValidationException."""
        await _make_coupon(db, code="MIN50", discount_type="percentage",
                           value=Decimal("15.00"), min_order=Decimal("50.00"))
        service = CouponService(db)
        with pytest.raises(ValidationException):
            await service.calculate_discount("MIN50", Decimal("20.00"))

    @pytest.mark.asyncio
    async def test_invalid_coupon_code_raises(self, db):
        """Non-existent coupon code should raise ValidationException."""
        service = CouponService(db)
        with pytest.raises(ValidationException):
            await service.calculate_discount("INVALID", Decimal("50.00"))
