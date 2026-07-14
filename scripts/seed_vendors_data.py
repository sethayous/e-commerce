#!/usr/bin/env python3
"""
Seeds a fresh batch of vendor accounts.

Unlike seed_admin.py / seed_categories.py, vendors are *additive*: every run
creates `count` (default 10) brand-new vendor accounts on top of whatever is
already in the database, never reusing or duplicating an email or username
that already exists.

Vendor emails/usernames are sequentially numbered (vendor001, vendor002,
...), picking up wherever the last run left off — see
`utils.allocate_numbered_identity`. All vendors share one simple password
(VENDOR_PASSWORD below) so they're easy to log into for testing; only the
email/username/store name differ per account.

Each vendor is also assigned a "specialty" category here (electronics,
books, etc.) purely as an in-memory hint for seed_products_data.py to use —
see `utils.SeededVendor`. It is NOT stored anywhere, since the User model
has no such column; it's what gives different vendors different-looking
catalogs instead of every vendor selling a random mix of everything.
"""

from __future__ import annotations

# --- Make the repo root importable (so `app.*` imports below resolve) -----
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import asyncio
import random

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth.user import User
from app.models.enums.user import UserRole
from seed_categories import CATEGORIES
from utils import (
    SeededVendor,
    allocate_numbered_identity,
    build_engine_and_factory,
    get_existing_user_emails,
    get_existing_usernames,
    make_password_hash,
    step,
    success,
)

VENDOR_PASSWORD = "VendorPass1"
VENDOR_EMAIL_DOMAIN = "example.com"
VENDOR_USERNAME_PREFIX = "vendor"

# A handful of believable store names per category, so a vendor's display
# name matches what it actually sells. If a run ever needs more names than a
# category has here (unlikely — at most ~2 vendors land in the same
# category per run of 10), names are simply reused; full_name has no
# uniqueness constraint, so that's harmless.
STORE_NAMES: dict[str, list[str]] = {
    "electronics": [
        "Nova Electronics Co.",
        "CircuitHive Tech",
        "Voltway Gadgets",
        "Byteform Devices",
        "Signal & Spark Electronics",
        "Pixel Forge Tech",
    ],
    "clothing": [
        "Northfield Apparel Co.",
        "Harbor & Thread",
        "Wildwood Clothing Co.",
        "Meridian Menswear",
        "Birchline Fashion House",
        "Coastal Thread Co.",
    ],
    "books": [
        "The Reading Nook",
        "Storyline Books Co.",
        "Chapter & Verse Books",
        "Inkwell Book Traders",
        "Paper Owl Books",
        "The Bindery Bookshop",
    ],
    "home-garden": [
        "Hearthstone Home Goods",
        "Willow & Oak Living",
        "Cedar Grove Home Co.",
        "Northlane Interiors",
        "Rivermill Home & Garden",
        "Thistle & Co. Living",
    ],
    "sports": [
        "Summit Sports Co.",
        "Ridgeline Outdoor Gear",
        "Trailhead Athletics",
        "Basecamp Sports Supply",
        "Momentum Fitness Co.",
        "Outland Gear Co.",
    ],
    "beauty": [
        "Lumine Beauty Co.",
        "Petal & Stone Skincare",
        "Glow Lab Cosmetics",
        "Bloomwell Beauty",
        "Aurelia Skincare Co.",
        "Bare Bloom Beauty",
    ],
    "toys": [
        "Playnest Toy Co.",
        "Tinker Town Toys",
        "Wonderblock Kids",
        "Little Explorers Co.",
        "BrightBrick Toy Traders",
        "Sprocket & Sprout",
    ],
    "food-grocery": [
        "Harvest & Co. Pantry",
        "Golden Field Foods",
        "Meadowbrook Market",
        "Sunridge Provisions",
        "Orchard Lane Grocers",
        "Pure Pantry Co.",
    ],
}

# Safety net: if seed_categories.CATEGORIES ever changes, this fails loudly
# at import time instead of KeyError-ing deep inside a loop later.
_ALL_CATEGORY_SLUGS = [c["slug"] for c in CATEGORIES]
assert set(STORE_NAMES.keys()) == set(_ALL_CATEGORY_SLUGS), (
    "STORE_NAMES in seed_vendors_data.py is out of sync with CATEGORIES in "
    "seed_categories.py — every category needs a list of store names."
)


async def seed_vendors(session: AsyncSession, count: int = 10) -> list[SeededVendor]:
    """Create `count` brand-new vendor accounts and return them."""
    step(f"🏪 Creating {count} new vendors…")

    existing_emails = await get_existing_user_emails(session)
    existing_usernames = await get_existing_usernames(session)

    # Shuffle so which categories get "doubled up" (when count > number of
    # categories) varies from run to run instead of always being the same
    # trailing ones.
    category_slugs = list(STORE_NAMES.keys())
    random.shuffle(category_slugs)

    seeded: list[SeededVendor] = []
    for i in range(count):
        specialty_slug = category_slugs[i % len(category_slugs)]
        store_name = random.choice(STORE_NAMES[specialty_slug])

        email, username = allocate_numbered_identity(
            VENDOR_USERNAME_PREFIX,
            VENDOR_EMAIL_DOMAIN,
            existing_emails,
            existing_usernames,
        )

        vendor = User(
            email=email,
            username=username,
            hashed_password=make_password_hash(VENDOR_PASSWORD),
            full_name=store_name,
            role=UserRole.VENDOR,
            is_active=True,
            is_email_verified=True,
        )
        session.add(vendor)
        seeded.append(SeededVendor(user=vendor, specialty_slug=specialty_slug))

    await session.flush()
    success(f"{count} vendors created (all use password: {VENDOR_PASSWORD}).")
    return seeded


async def _run_standalone() -> None:
    engine, factory = build_engine_and_factory()
    async with factory() as session:
        await seed_vendors(session)
        await session.commit()
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(_run_standalone())
