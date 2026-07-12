#!/usr/bin/env python3
"""
Seeds discount coupons.

Standalone:  python scripts/seed_coupons.py
As a module: from seed_coupons import seed_coupons, COUPONS
"""

from __future__ import annotations

import asyncio
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from utils import get_engine_and_factory, print_step

from app.models.marketing.coupon import Coupon

COUPONS = [
    {
        "code": "WELCOME10",
        "description": "10% off first order",
        "discount_type": "percentage",
        "discount_value": Decimal("10.00"),
        "minimum_order_amount": Decimal("25.00"),
        "max_uses": 1000,
    },
    {
        "code": "SAVE20",
        "description": "$20 off orders over $100",
        "discount_type": "fixed",
        "discount_value": Decimal("20.00"),
        "minimum_order_amount": Decimal("100.00"),
        "max_uses": 500,
    },
    {
        "code": "FLASH50",
        "description": "50% flash sale",
        "discount_type": "percentage",
        "discount_value": Decimal("50.00"),
        "minimum_order_amount": Decimal("0.00"),
        "max_uses": 100,
    },
]


async def seed_coupons(session: AsyncSession) -> list[Coupon]:
    """Create all coupons and return them."""
    print_step("🎟️  Creating coupons…")
    coupons = [Coupon(**cdata) for cdata in COUPONS]
    session.add_all(coupons)
    await session.flush()
    return coupons


async def main() -> None:
    engine, factory = get_engine_and_factory()
    async with factory() as session:
        await seed_coupons(session)
        await session.commit()
    await engine.dispose()
    print(f"✅ {len(COUPONS)} coupons seeded.")


if __name__ == "__main__":
    asyncio.run(main())
