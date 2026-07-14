#!/usr/bin/env python3
"""
Seeds the fixed set of promotional coupons.

Coupons are "idempotent" data, just like categories: WELCOME10 should only
ever exist once. Re-running this looks each one up by its code first and
only inserts the ones that are missing.
"""

from __future__ import annotations

# --- Make the repo root importable (so `app.*` imports below resolve) -----
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import asyncio
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.marketing.coupon import Coupon
from utils import build_engine_and_factory, get_existing_coupon_codes, step, success

COUPONS: list[dict] = [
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
    """Ensure every coupon in COUPONS exists; return the newly created ones."""
    step("🎟️  Checking coupons…")

    existing_codes = await get_existing_coupon_codes(session)

    created = 0
    new_coupons: list[Coupon] = []
    for cdata in COUPONS:
        if cdata["code"] in existing_codes:
            continue
        coupon = Coupon(**cdata)
        session.add(coupon)
        new_coupons.append(coupon)
        created += 1

    await session.flush()
    success(
        f"Coupons ready ({created} created, {len(COUPONS) - created} already existed)."
    )
    return new_coupons


async def _run_standalone() -> None:
    engine, factory = build_engine_and_factory()
    async with factory() as session:
        await seed_coupons(session)
        await session.commit()
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(_run_standalone())
