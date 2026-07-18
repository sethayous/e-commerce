#!/usr/bin/env python3
"""Upsert active demonstration coupons shown on the public Deals page."""

from __future__ import annotations

import asyncio
import os
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth.user import User
from app.models.marketing.coupon import Coupon
from utils import build_engine_and_factory, step, success

COUPONS: list[dict] = [
    {
        "code": "WELCOME10",
        "description": "10% off your first PhsarKhmer order",
        "discount_type": "percentage",
        "discount_value": Decimal("10.00"),
        "minimum_order_amount": Decimal("25.00"),
        "max_uses": 1000,
        "usage_limit_per_user": 1,
    },
    {
        "code": "SAVE20",
        "description": "$20 off orders of $100 or more",
        "discount_type": "fixed",
        "discount_value": Decimal("20.00"),
        "minimum_order_amount": Decimal("100.00"),
        "max_uses": 500,
        "usage_limit_per_user": 3,
    },
    {
        "code": "KHMER15",
        "description": "15% marketplace promotion",
        "discount_type": "percentage",
        "discount_value": Decimal("15.00"),
        "minimum_order_amount": Decimal("40.00"),
        "max_uses": 800,
        "usage_limit_per_user": 2,
    },
    {
        "code": "WEEKEND5",
        "description": "$5 off any order over $30",
        "discount_type": "fixed",
        "discount_value": Decimal("5.00"),
        "minimum_order_amount": Decimal("30.00"),
        "max_uses": 1500,
        "usage_limit_per_user": 5,
    },
    {
        "code": "FLASH30",
        "description": "30% off during the demonstration campaign",
        "discount_type": "percentage",
        "discount_value": Decimal("30.00"),
        "minimum_order_amount": Decimal("60.00"),
        "max_uses": 200,
        "usage_limit_per_user": 1,
    },
]


async def seed_coupons(
    session: AsyncSession,
    *,
    created_by: User | None = None,
) -> list[Coupon]:
    step("🎟️  Upserting Deals-page coupons…")
    result = await session.execute(
        select(Coupon).where(Coupon.code.in_([item["code"] for item in COUPONS]))
    )
    existing = {coupon.code: coupon for coupon in result.scalars().all()}

    now = datetime.now(timezone.utc)
    created = 0
    seeded: list[Coupon] = []
    for index, data in enumerate(COUPONS):
        coupon = existing.get(data["code"])
        if coupon is None:
            coupon = Coupon(code=data["code"])
            session.add(coupon)
            created += 1

        coupon.description = data["description"]
        coupon.discount_type = data["discount_type"]
        coupon.discount_value = data["discount_value"]
        coupon.minimum_order_amount = data["minimum_order_amount"]
        coupon.max_uses = data["max_uses"]
        coupon.usage_limit_per_user = data["usage_limit_per_user"]
        coupon.current_uses = min(coupon.current_uses or 0, data["max_uses"] - 1)
        coupon.is_active = True
        coupon.starts_at = now - timedelta(days=30 + index)
        coupon.expires_at = now + timedelta(days=120 + index * 15)
        if created_by is not None:
            coupon.created_by = coupon.created_by or created_by.id
            coupon.updated_by = created_by.id
        seeded.append(coupon)

    await session.flush()
    success(f"Coupons ready ({created} created, {len(seeded) - created} updated).")
    return seeded


async def _run_standalone() -> None:
    engine, factory = build_engine_and_factory()
    async with factory() as session:
        await seed_coupons(session)
        await session.commit()
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(_run_standalone())
