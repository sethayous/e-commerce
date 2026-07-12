#!/usr/bin/env python3
"""
Seeds 10 vendor accounts (one per "store" in the marketplace).

Standalone:  python scripts/seed_vendors_data.py
As a module: from seed_vendors_data import seed_vendors, VENDORS
"""

from __future__ import annotations

import asyncio

from sqlalchemy.ext.asyncio import AsyncSession

from utils import create_user, get_engine_and_factory, print_step

from app.models.auth.user import User
from app.models.enums.user import UserRole

# All 10 vendors share one password so it's easy to log in as any of them
# while testing. Dev seed data only - never used in production.
VENDOR_PASSWORD = "VendorPass1"

VENDORS = [
    {"email": "vendor@example.com", "username": "acme_vendor", "password": VENDOR_PASSWORD, "full_name": "ACME Store", "role": UserRole.VENDOR},
    {"email": "techhub@example.com", "username": "techhub_vendor", "password": VENDOR_PASSWORD, "full_name": "TechHub Gadgets", "role": UserRole.VENDOR},
    {"email": "urbanthreads@example.com", "username": "urbanthreads_vendor", "password": VENDOR_PASSWORD, "full_name": "Urban Threads Co.", "role": UserRole.VENDOR},
    {"email": "chapterverse@example.com", "username": "chapterverse_vendor", "password": VENDOR_PASSWORD, "full_name": "Chapter & Verse Books", "role": UserRole.VENDOR},
    {"email": "homehearth@example.com", "username": "homehearth_vendor", "password": VENDOR_PASSWORD, "full_name": "Home & Hearth", "role": UserRole.VENDOR},
    {"email": "peakperformance@example.com", "username": "peakperformance_vendor", "password": VENDOR_PASSWORD, "full_name": "Peak Performance Sports", "role": UserRole.VENDOR},
    {"email": "glowbeauty@example.com", "username": "glowbeauty_vendor", "password": VENDOR_PASSWORD, "full_name": "Glow Beauty Co.", "role": UserRole.VENDOR},
    {"email": "wondertoys@example.com", "username": "wondertoys_vendor", "password": VENDOR_PASSWORD, "full_name": "Wonder Toys", "role": UserRole.VENDOR},
    {"email": "freshfields@example.com", "username": "freshfields_vendor", "password": VENDOR_PASSWORD, "full_name": "Fresh Fields Market", "role": UserRole.VENDOR},
    {"email": "nextgen@example.com", "username": "nextgen_vendor", "password": VENDOR_PASSWORD, "full_name": "NextGen Electronics", "role": UserRole.VENDOR},
]


async def seed_vendors(session: AsyncSession) -> list[User]:
    """Create all 10 vendor accounts. Returned in the same order as VENDORS,
    since seed_products_data.py distributes 10 products per vendor by
    walking this list in order."""
    print_step("🏪 Creating vendors…")
    vendors = [await create_user(session, **vdata) for vdata in VENDORS]
    await session.flush()  # assigns PKs so products can FK to these
    return vendors


async def main() -> None:
    engine, factory = get_engine_and_factory()
    async with factory() as session:
        await seed_vendors(session)
        await session.commit()
    await engine.dispose()
    print(f"✅ {len(VENDORS)} vendors seeded.")
    print(f"\n  Example vendor login: {VENDORS[0]['email']} / {VENDOR_PASSWORD}")
    print("  (same password for all 10 vendors)")


if __name__ == "__main__":
    asyncio.run(main())
