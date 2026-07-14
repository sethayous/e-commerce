#!/usr/bin/env python3
"""
Runs every seed script in order:

    1. seed_admin      — 1 admin account           (idempotent — skipped if it exists)
    2. seed_categories — 8 fixed categories         (idempotent — skipped if they exist)
    3. seed_vendors    — 10 NEW vendor accounts     (additive  — always adds 10 more)
    4. seed_customers  — 10 NEW customer accounts   (additive  — always adds 10 more)
    5. seed_products   — 10 NEW products per new vendor = 100 products (additive)
    6. seed_coupons    — 3 fixed coupons            (idempotent — skipped if they exist)

Safe to run again and again: the admin, categories, and coupons are never
duplicated, while vendors/customers/products always grow by exactly
10 / 10 / 100 more, picking up numbering wherever the previous run left off.

Run AFTER running Alembic migrations:

    docker compose exec api python scripts/seed_all.py

Or directly:

    python scripts/seed_all.py

WARNING: Never run this against a production database — it creates
         accounts with simple, well-known passwords (see each seed_*.py
         file for the exact values). It never deletes anything, so it's
         safe to run repeatedly in development.
"""

from __future__ import annotations

# --- Make the repo root importable (so `app.*` imports below resolve) -----
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import asyncio

from seed_admin import ADMIN_USER, seed_admin
from seed_categories import seed_categories
from seed_coupons import seed_coupons
from seed_customers_data import CUSTOMER_PASSWORD, seed_customers
from seed_products_data import seed_products
from seed_vendors_data import VENDOR_PASSWORD, seed_vendors
from utils import build_engine_and_factory

VENDORS_PER_RUN = 10
CUSTOMERS_PER_RUN = 10
PRODUCTS_PER_VENDOR = 10


async def seed_all() -> None:
    print("🌱 Starting database seed…")

    engine, factory = build_engine_and_factory()
    async with factory() as session:
        await seed_admin(session)
        category_map = await seed_categories(session)
        vendors = await seed_vendors(session, count=VENDORS_PER_RUN)
        customers = await seed_customers(session, count=CUSTOMERS_PER_RUN)
        products = await seed_products(
            session,
            vendors=vendors,
            category_map=category_map,
            products_per_vendor=PRODUCTS_PER_VENDOR,
        )
        await seed_coupons(session)

        # One commit for the whole run: if anything above fails, nothing
        # from this run is persisted (no half-created batch of vendors with
        # no products, etc).
        await session.commit()

    await engine.dispose()

    print("\n✅ Seed complete!")
    print(f"\n  Admin:     {ADMIN_USER['email']} / {ADMIN_USER['password']}")
    print(
        f"  Vendors:   {vendors[0].user.email} … {vendors[-1].user.email}  (password: {VENDOR_PASSWORD})"
    )
    print(
        f"  Customers: {customers[0].email} … {customers[-1].email}  (password: {CUSTOMER_PASSWORD})"
    )
    print(f"  Products:  {len(products)} created this run")
    print(
        "\n  Run this script again anytime for another 10 vendors, 10 customers, and 100 products."
    )
    print("  API docs: http://localhost:8000/docs")


if __name__ == "__main__":
    asyncio.run(seed_all())
