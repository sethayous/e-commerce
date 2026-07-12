#!/usr/bin/env python3
"""
Development seed data script.

Runs every seeder in one shared session/transaction, in dependency order:

    categories → admin → vendors → customers → products → coupons

(products need vendors and categories to already have IDs, so those two
run first; everything else is independent of one another)

Run AFTER running Alembic migrations:

    docker compose exec api python scripts/seed_all.py

Or directly:
    python scripts/seed_all.py

WARNING: intended for local development only. Never run against production.
"""

from __future__ import annotations

import asyncio

from utils import get_engine_and_factory

from seed_admin import ADMIN_USER, seed_admin
from seed_categories import seed_categories
from seed_coupons import COUPONS, seed_coupons
from seed_customers_data import CUSTOMER_PASSWORD, CUSTOMERS, seed_customers
from seed_products_data import seed_products
from seed_vendors_data import VENDOR_PASSWORD, VENDORS, seed_vendors


async def seed() -> None:
    print("🌱 Starting database seed…")

    engine, factory = get_engine_and_factory()

    async with factory() as session:
        category_map = await seed_categories(session)
        await seed_admin(session)
        vendors = await seed_vendors(session)
        await seed_customers(session)
        await seed_products(session, vendors, category_map)
        await seed_coupons(session)

        await session.commit()

    await engine.dispose()

    print("\n✅ Seed complete!")
    print(f"\n  Admin:    {ADMIN_USER['email']} / {ADMIN_USER['password']}")
    print(f"  Vendor:   {VENDORS[0]['email']} / {VENDOR_PASSWORD}  ({len(VENDORS)} vendors, same password)")
    print(f"  Customer: {CUSTOMERS[0]['email']} / {CUSTOMER_PASSWORD}  ({len(CUSTOMERS)} customers, same password)")
    print(f"\n  Products: {len(VENDORS)} vendors x 10 each = {len(VENDORS) * 10}")
    print(f"  Coupons:  {', '.join(c['code'] for c in COUPONS)}")
    print("\n  API docs: http://localhost:8000/docs")


if __name__ == "__main__":
    asyncio.run(seed())
