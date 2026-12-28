"""Shared deterministic factories for checkout, order, and payment tests."""

from __future__ import annotations

import uuid
from decimal import Decimal
from functools import lru_cache

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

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
from app.schemas.order import CheckoutRequest

DEFAULT_ADDRESS: dict[str, str] = {
    "full_name": "Test Buyer",
    "address_line1": "123 Main St",
    "city": "New York",
    "state": "NY",
    "country": "US",
    "postal_code": "10001",
}


@lru_cache(maxsize=1)
def default_password_hash() -> str:
    return hash_password("Pass1234")


async def seed_user(
    db: AsyncSession,
    *,
    role: UserRole = UserRole.CUSTOMER,
    full_name: str | None = None,
    aba_qr_url: str | None = None,
    password: str = "Pass1234",
    **overrides,
) -> User:
    suffix = uuid.uuid4().hex[:10]
    hashed = (
        default_password_hash()
        if password == "Pass1234"
        else hash_password(password)
    )
    values = {
        "email": f"{role.value}-{suffix}@test.com",
        "username": f"user_{suffix}",
        "hashed_password": hashed,
        "full_name": full_name or f"Test {role.value.title()}",
        "role": role,
        "is_active": True,
        "is_email_verified": True,
        "aba_qr_url": aba_qr_url,
    }
    values.update(overrides)
    user = User(**values)
    db.add(user)
    await db.flush()
    return user


async def seed_variant(
    db: AsyncSession,
    vendor_id: uuid.UUID,
    *,
    price: Decimal = Decimal("19.99"),
    sale_price: Decimal | None = None,
    stock: int = 50,
    quantity_reserved: int = 0,
    sku: str | None = None,
    name: str = "Default",
    price_modifier: Decimal = Decimal("0.00"),
    product_is_active: bool = True,
    variant_is_active: bool = True,
    category: Category | None = None,
) -> ProductVariant:
    suffix = uuid.uuid4().hex[:10]
    if category is None:
        category = Category(name=f"Cat {suffix}", slug=f"cat-{suffix}")
        db.add(category)
        await db.flush()
    product = Product(
        vendor_id=vendor_id,
        category_id=category.id,
        name=f"Product {suffix}",
        slug=f"product-{suffix}",
        sku=f"SKU-{suffix}",
        base_price=price,
        sale_price=sale_price,
        is_active=product_is_active,
    )
    variant = ProductVariant(
        product=product,
        name=name,
        sku=sku or f"VAR-{suffix}",
        price_modifier=price_modifier,
        is_active=variant_is_active,
    )
    inventory = Inventory(
        variant=variant,
        quantity_on_hand=stock,
        quantity_reserved=quantity_reserved,
    )
    db.add_all([product, variant, inventory])
    await db.flush()
    return variant


async def seed_coupon(
    db: AsyncSession,
    *,
    code: str | None = None,
    discount_type: str = "percentage",
    discount_value: Decimal = Decimal("10.00"),
    minimum_order_amount: Decimal = Decimal("0.00"),
    max_uses: int | None = None,
    usage_limit_per_user: int | None = None,
    is_active: bool = True,
    current_uses: int = 0,
    starts_at=None,
    expires_at=None,
) -> Coupon:
    coupon = Coupon(
        code=code or f"SAVE{uuid.uuid4().hex[:8].upper()}",
        discount_type=discount_type,
        discount_value=discount_value,
        minimum_order_amount=minimum_order_amount,
        max_uses=max_uses,
        usage_limit_per_user=usage_limit_per_user,
        is_active=is_active,
        current_uses=current_uses,
        starts_at=starts_at,
        expires_at=expires_at,
    )
    db.add(coupon)
    await db.flush()
    return coupon


async def add_to_cart(
    db: AsyncSession,
    user_id: uuid.UUID,
    variant: ProductVariant,
    *,
    quantity: int = 1,
    unit_price: Decimal | None = None,
) -> tuple[Cart, CartItem]:
    result = await db.execute(
        select(Cart)
        .where(Cart.user_id == user_id)
        .options(selectinload(Cart.items))
    )
    cart = result.scalar_one_or_none()
    if cart is None:
        cart = Cart(user_id=user_id)
        db.add(cart)
        await db.flush()
        await db.refresh(cart, attribute_names=["items"])
    item = CartItem(
        variant=variant,
        quantity=quantity,
        unit_price=(
            unit_price
            if unit_price is not None
            else (variant.product.sale_price or variant.product.base_price)
        ),
    )
    db.add(item)
    cart.items.append(item)
    await db.flush()
    return cart, item


def checkout_payload(**overrides) -> CheckoutRequest:
    values: dict = {
        "shipping_address": dict(DEFAULT_ADDRESS),
        "payment_provider": "stripe",
    }
    values.update(overrides)
    return CheckoutRequest(**values)


def checkout_payload_dict(**overrides) -> dict:
    values: dict = {
        "shipping_address": dict(DEFAULT_ADDRESS),
        "payment_provider": "stripe",
    }
    values.update(overrides)
    return values
