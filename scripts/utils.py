#!/usr/bin/env python3
"""
Shared helpers for the scripts/ seed package.

Every seed_*.py script in this folder imports from here instead of
re-implementing its own DB connection, password hashing, slug-building, or
"make this value unique" logic. If the database URL, hashing scheme, or
naming rules ever change, this is the one place to fix it.

Two different safety strategies are used across the seed scripts, and the
helpers below support both:

  1. Idempotent seeding (admin, categories, coupons) — these are fixed,
     "one-time" records. Re-running seed_all.py should find them already in
     the database and skip them instead of creating duplicates.

  2. Additive seeding (vendors, customers, products) — the brief asks for a
     *new* batch of 10 vendors / 10 customers / 100 products every time
     seed_all.py runs, without ever colliding with anything already in the
     database. `allocate_numbered_identity` and the `unique_*` helpers all
     follow the same idea: keep proposing candidates until one is free, then
     reserve it immediately so the *next* candidate generated later in the
     same run doesn't collide with it either (important, since we generate
     up to 100 records in a loop before anything is committed to the DB).
"""

from __future__ import annotations

# --- Make the repo root importable (so `app.*` imports below resolve) -----
# Every seed_*.py file repeats this (instead of relying only on this one
# copy) so each script also works correctly if it's ever imported before
# this file, or run completely standalone. See seed_all.py for more.
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import random
import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config.settings import settings
from app.core.security.tokens import hash_password
from app.models.auth.user import User
from app.models.catalog.category import Category
from app.models.catalog.product import Product
from app.models.marketing.coupon import Coupon


# ── Database plumbing ───────────────────────────────────────────────────────


def build_engine_and_factory() -> tuple[AsyncEngine, async_sessionmaker[AsyncSession]]:
    """
    Create a fresh async engine + session factory.

    seed_all.py calls this once and shares the resulting session across
    every seed_*() function so the whole run is one transaction. Each
    individual script also calls this in its own `if __name__ ==
    "__main__"` block so it can still be run completely standalone, e.g.
    `python scripts/seed_admin.py`.
    """
    engine = create_async_engine(settings.ASYNC_DATABASE_URL, echo=False)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    return engine, factory


# ── Auth helpers ─────────────────────────────────────────────────────────────


def make_password_hash(plain_password: str) -> str:
    """Thin wrapper so every script hashes passwords the exact same way."""
    return hash_password(plain_password)


# ── Vendor <-> category pairing ─────────────────────────────────────────────


@dataclass
class SeededVendor:
    """
    A vendor User paired with the category slug it "specializes" in.

    The specialty is only a seeding-time convenience so seed_products_data.py
    knows what kind of catalog to build for this vendor (e.g. an
    "electronics" vendor gets electronics products, not a random mix of
    everything). It is NOT a real column on User — the schema has no such
    field — so it only ever lives in memory during a single run and is never
    persisted.
    """

    user: User
    specialty_slug: str


# ── Text / number helpers ───────────────────────────────────────────────────

_SLUG_STRIP_RE = re.compile(r"[^a-z0-9]+")


def slugify(text: str) -> str:
    """
    Turn a product/category name into a URL-safe slug.

    Does what the original script did by hand (lowercase, spaces to
    hyphens, quotes stripped) but also collapses any *other* punctuation,
    since generated product names occasionally include things like "4K",
    "7-in-1", or an ampersand.
    """
    slug = text.lower().strip()
    slug = _SLUG_STRIP_RE.sub("-", slug)
    return slug.strip("-")


def round_money(value: Decimal) -> Decimal:
    """Round a Decimal to 2 decimal places (standard 'round half up')."""
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def random_price(low: float, high: float) -> Decimal:
    """A random Decimal price in [low, high], rounded to cents."""
    return round_money(Decimal(str(round(random.uniform(low, high), 2))))


def maybe_sale_price(base_price: Decimal, chance: float = 0.3) -> Decimal | None:
    """
    `chance` of the time, return a discounted price 10-35% below
    `base_price`. Otherwise return None (no sale) — same idea as the
    original PRODUCTS list, where only some items had a sale_price.
    """
    if random.random() > chance:
        return None
    discount = Decimal(str(round(random.uniform(0.10, 0.35), 2)))
    return round_money(base_price * (Decimal("1") - discount))


def random_rating() -> Decimal:
    """A plausible average rating between 3.5 and 5.0."""
    return Decimal(str(round(random.uniform(3.5, 5.0), 1)))


# ── Person-name pool (customers + book authors share this) ─────────────────

_FIRST_NAMES = [
    "Olivia",
    "Liam",
    "Emma",
    "Noah",
    "Ava",
    "Ethan",
    "Sophia",
    "Mason",
    "Isabella",
    "Lucas",
    "Mia",
    "Elijah",
    "Amelia",
    "James",
    "Harper",
    "Benjamin",
    "Evelyn",
    "Henry",
    "Abigail",
    "Alexander",
    "Ella",
    "Daniel",
    "Scarlett",
    "Matthew",
    "Grace",
    "Sebastian",
    "Chloe",
    "Jack",
    "Victoria",
    "Owen",
    "Zoey",
    "Wyatt",
    "Layla",
    "Julian",
    "Nora",
    "Levi",
    "Hannah",
    "David",
    "Lily",
    "Gabriel",
]

_LAST_NAMES = [
    "Smith",
    "Johnson",
    "Williams",
    "Brown",
    "Jones",
    "Garcia",
    "Miller",
    "Davis",
    "Rodriguez",
    "Martinez",
    "Hernandez",
    "Lopez",
    "Wilson",
    "Anderson",
    "Thomas",
    "Taylor",
    "Moore",
    "Jackson",
    "Martin",
    "Lee",
    "Perez",
    "Thompson",
    "White",
    "Harris",
    "Sanchez",
    "Clark",
    "Ramirez",
    "Lewis",
    "Robinson",
    "Walker",
    "Young",
    "Allen",
    "King",
    "Wright",
    "Scott",
    "Torres",
    "Nguyen",
    "Hill",
    "Flores",
    "Green",
]


def random_person_name() -> str:
    """A plausible "First Last" human name, used for customers and authors."""
    return f"{random.choice(_FIRST_NAMES)} {random.choice(_LAST_NAMES)}"


# ── Uniqueness helpers ───────────────────────────────────────────────────────


def unique_value(base: str, existing: set[str], *, separator: str = "-") -> str:
    """
    Generic 'append -2, -3, ...' resolver: return `base` if it's free,
    otherwise the first `base{separator}N` that is. Reserves whatever it
    returns in `existing`, so later calls in the same run see it as taken.
    """
    if base not in existing:
        existing.add(base)
        return base

    counter = 2
    candidate = f"{base}{separator}{counter}"
    while candidate in existing:
        counter += 1
        candidate = f"{base}{separator}{counter}"
    existing.add(candidate)
    return candidate


def unique_slug(base: str, existing: set[str]) -> str:
    return unique_value(base, existing, separator="-")


def unique_sku(base: str, existing: set[str]) -> str:
    return unique_value(base, existing, separator="-")


def allocate_numbered_identity(
    prefix: str,
    domain: str,
    existing_emails: set[str],
    existing_usernames: set[str],
    *,
    start: int = 1,
    width: int = 3,
) -> tuple[str, str]:
    """
    Find the next free "{prefix}{NNN}" slot for a new vendor/customer, e.g.
    prefix="vendor" -> email "vendor011@example.com", username "vendor011".

    Checks BOTH the email and username candidate against what's already in
    the database (or already handed out earlier in this same run) and skips
    ahead until neither collides. Reserves both in the `existing_*` sets
    before returning them, so this is safe to call in a tight loop.
    """
    idx = start
    while True:
        tag = f"{prefix}{idx:0{width}d}"
        email = f"{tag}@{domain}"
        if email not in existing_emails and tag not in existing_usernames:
            existing_emails.add(email)
            existing_usernames.add(tag)
            return email, tag
        idx += 1


# ── Lookups: what already exists in the database ────────────────────────────
#
# Each of these is called once at the start of a seed_*() function to build
# the `existing` sets that the uniqueness helpers above check against. One
# query up front (instead of a query per candidate) keeps a 100-product run
# fast and avoids any race between "check" and "use".


async def get_existing_user_emails(session: AsyncSession) -> set[str]:
    result = await session.execute(select(User.email))
    return {row[0] for row in result.all()}


async def get_existing_usernames(session: AsyncSession) -> set[str]:
    result = await session.execute(select(User.username))
    return {row[0] for row in result.all()}


async def get_existing_category_slugs(session: AsyncSession) -> set[str]:
    result = await session.execute(select(Category.slug))
    return {row[0] for row in result.all()}


async def get_existing_product_slugs(session: AsyncSession) -> set[str]:
    result = await session.execute(select(Product.slug))
    return {row[0] for row in result.all()}


async def get_existing_product_skus(session: AsyncSession) -> set[str]:
    result = await session.execute(select(Product.sku))
    return {row[0] for row in result.all()}


async def get_existing_coupon_codes(session: AsyncSession) -> set[str]:
    result = await session.execute(select(Coupon.code))
    return {row[0] for row in result.all()}


# ── Console output helpers ──────────────────────────────────────────────────


def step(msg: str) -> None:
    print(f"  {msg}")


def success(msg: str) -> None:
    print(f"✅ {msg}")
