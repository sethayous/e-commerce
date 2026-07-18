#!/usr/bin/env python3
"""Upsert ten deterministic vendor stores with local profile images.

The seed intentionally leaves ``aba_qr_url`` empty. Vendors can demonstrate
the KHQR upload workflow themselves from the Store tab.
"""

from __future__ import annotations

import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth.user import User
from app.models.enums.user import UserRole
from seed_assets import AssetRequest, ensure_assets
from utils import (
    SeededVendor,
    build_engine_and_factory,
    make_password_hash,
    step,
    success,
)

VENDOR_PASSWORD = "VendorPass1"

VENDOR_SPECS: list[dict[str, str]] = [
    {
        "username": "vendor001",
        "email": "vendor001@example.com",
        "full_name": "Angkor Tech Hub",
        "specialty_slug": "electronics",
        "phone": "+855 10 100 001",
        "photo_query": "modern electronics store cambodia",
    },
    {
        "username": "vendor002",
        "email": "vendor002@example.com",
        "full_name": "Mekong Style House",
        "specialty_slug": "clothing",
        "phone": "+855 10 100 002",
        "photo_query": "fashion clothing boutique store",
    },
    {
        "username": "vendor003",
        "email": "vendor003@example.com",
        "full_name": "Phnom Penh Book Corner",
        "specialty_slug": "books",
        "phone": "+855 10 100 003",
        "photo_query": "cozy independent bookstore",
    },
    {
        "username": "vendor004",
        "email": "vendor004@example.com",
        "full_name": "Tonle Home Living",
        "specialty_slug": "home-garden",
        "phone": "+855 10 100 004",
        "photo_query": "home decor furniture store",
    },
    {
        "username": "vendor005",
        "email": "vendor005@example.com",
        "full_name": "KhmerFit Sports",
        "specialty_slug": "sports",
        "phone": "+855 10 100 005",
        "photo_query": "sports fitness equipment shop",
    },
    {
        "username": "vendor006",
        "email": "vendor006@example.com",
        "full_name": "Lotus Glow Beauty",
        "specialty_slug": "beauty",
        "phone": "+855 10 100 006",
        "photo_query": "beauty skincare cosmetics shop",
    },
    {
        "username": "vendor007",
        "email": "vendor007@example.com",
        "full_name": "WonderKids Cambodia",
        "specialty_slug": "toys",
        "phone": "+855 10 100 007",
        "photo_query": "colorful educational toy store",
    },
    {
        "username": "vendor008",
        "email": "vendor008@example.com",
        "full_name": "FreshHarvest Market",
        "specialty_slug": "food-grocery",
        "phone": "+855 10 100 008",
        "photo_query": "fresh grocery market store",
    },
    {
        "username": "vendor009",
        "email": "vendor009@example.com",
        "full_name": "Digital Kampuchea",
        "specialty_slug": "electronics",
        "phone": "+855 10 100 009",
        "photo_query": "computer gadget technology store",
    },
    {
        "username": "vendor010",
        "email": "vendor010@example.com",
        "full_name": "Silk Road Fashion",
        "specialty_slug": "clothing",
        "phone": "+855 10 100 010",
        "photo_query": "premium clothing fashion boutique",
    },
]


async def seed_vendors(
    session: AsyncSession,
    count: int = 10,
) -> list[SeededVendor]:
    if count != len(VENDOR_SPECS):
        raise ValueError(
            f"The deterministic demo catalog defines exactly {len(VENDOR_SPECS)} vendors."
        )

    step("🏪 Upserting vendor stores and store photos…")
    avatar_urls = await ensure_assets(
        [
            AssetRequest(
                kind="vendor",
                key=spec["username"],
                title=spec["full_name"],
                subtitle="Verified PhsarKhmer Store",
                query=spec["photo_query"],
                category_slug=spec["specialty_slug"],
                width=720,
                height=720,
            )
            for spec in VENDOR_SPECS
        ]
    )

    result = await session.execute(
        select(User).where(
            or_(
                User.email.in_([spec["email"] for spec in VENDOR_SPECS]),
                User.username.in_([spec["username"] for spec in VENDOR_SPECS]),
            )
        )
    )
    matched_users = list(result.scalars().all())
    by_email = {user.email: user for user in matched_users}
    by_username = {user.username: user for user in matched_users}

    seeded: list[SeededVendor] = []
    created = 0
    for spec in VENDOR_SPECS:
        vendor = by_email.get(spec["email"]) or by_username.get(spec["username"])
        if vendor is None:
            vendor = User(email=spec["email"], username=spec["username"])
            session.add(vendor)
            created += 1

        vendor.username = spec["username"]
        vendor.hashed_password = make_password_hash(VENDOR_PASSWORD)
        vendor.full_name = spec["full_name"]
        vendor.phone = spec["phone"]
        vendor.role = UserRole.VENDOR
        vendor.is_active = True
        vendor.is_email_verified = True
        vendor.avatar_url = avatar_urls[spec["username"]]
        vendor.aba_qr_url = None
        seeded.append(SeededVendor(user=vendor, specialty_slug=spec["specialty_slug"]))

    await session.flush()
    success(f"Vendors ready ({created} created, {len(seeded) - created} updated).")
    return seeded


async def _run_standalone() -> None:
    engine, factory = build_engine_and_factory()
    async with factory() as session:
        await seed_vendors(session)
        await session.commit()
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(_run_standalone())
