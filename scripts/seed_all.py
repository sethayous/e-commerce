#!/usr/bin/env python3
"""Create a complete deterministic PhsarKhmer demonstration dataset.

The script is idempotent: rerunning it updates the same admin, ten vendors,
ten customers, categories, coupons, products, variants, inventory, reviews,
wishlists and ML behavior events instead of adding duplicate batches.

Recommended clean demonstration setup::

    docker compose exec api python scripts/seed_all.py --reset

Normal safe refresh without deleting existing application data::

    docker compose exec api python scripts/seed_all.py

Set ``SEED_DOWNLOAD_IMAGES=false`` to skip remote photo attempts and generate
local SVG catalog artwork immediately. Any failed photo download also falls
back automatically, so seeding never depends on the image service.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from seed_admin import ADMIN_USER, seed_admin
from seed_categories import seed_categories
from seed_coupons import seed_coupons
from seed_customers_data import CUSTOMER_PASSWORD, seed_customers
from seed_demo_activity import seed_demo_activity
from seed_products_data import PRODUCTS_PER_VENDOR, seed_products
from seed_vendors_data import VENDOR_PASSWORD, VENDOR_SPECS, seed_vendors
from utils import build_engine_and_factory, step, success

VENDORS_PER_RUN = len(VENDOR_SPECS)
CUSTOMERS_PER_RUN = 10


async def reset_demo_database(session: AsyncSession) -> None:
    """Remove application data while preserving Alembic's revision table."""

    step("🧹 Resetting all development data (alembic_version is preserved)…")
    await session.execute(
        text(
            """
            DO $$
            DECLARE table_record RECORD;
            BEGIN
                FOR table_record IN
                    SELECT tablename
                    FROM pg_tables
                    WHERE schemaname = 'public'
                      AND tablename <> 'alembic_version'
                LOOP
                    EXECUTE format(
                        'TRUNCATE TABLE public.%I RESTART IDENTITY CASCADE',
                        table_record.tablename
                    );
                END LOOP;
            END $$;
            """
        )
    )
    success("Development data reset complete.")


async def seed_all(*, reset: bool = False) -> None:
    print("🌱 Starting deterministic PhsarKhmer demonstration seed…")

    engine, factory = build_engine_and_factory()
    try:
        async with factory() as session:
            if reset:
                await reset_demo_database(session)

            admin = await seed_admin(session)
            category_map = await seed_categories(session)
            vendors = await seed_vendors(session, count=VENDORS_PER_RUN)
            customers = await seed_customers(session, count=CUSTOMERS_PER_RUN)
            products = await seed_products(
                session,
                vendors=vendors,
                category_map=category_map,
                products_per_vendor=PRODUCTS_PER_VENDOR,
            )
            await seed_coupons(session, created_by=admin)
            await seed_demo_activity(
                session,
                customers=customers,
                products=products,
            )

            await session.commit()
    except Exception:
        # The context manager rolls back automatically, but the explicit
        # message makes seed failures easier to spot in Docker logs.
        print("❌ Seed failed. The current transaction was rolled back.")
        raise
    finally:
        await engine.dispose()

    print("\n✅ PhsarKhmer demonstration seed complete!")
    print(f"  Admin:     {ADMIN_USER['email']} / {ADMIN_USER['password']}")
    print(
        f"  Vendors:   vendor001@example.com … vendor010@example.com / {VENDOR_PASSWORD}"
    )
    print(
        f"  Customers: customer001@example.com … customer010@example.com / {CUSTOMER_PASSWORD}"
    )
    print(
        f"  Catalog:   {len(vendors) * PRODUCTS_PER_VENDOR} products with real variant combinations"
    )
    print("  Store QR:  intentionally empty; upload KHQR from each vendor Store tab")
    print(
        "  Cards:     intentionally empty; saved cards must be created through Stripe SetupIntents"
    )
    print("  API docs:  http://localhost:8000/docs")


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Delete all application data before seeding. Development only.",
    )
    return parser.parse_args()


if __name__ == "__main__":
    arguments = _parse_args()
    asyncio.run(seed_all(reset=arguments.reset))
