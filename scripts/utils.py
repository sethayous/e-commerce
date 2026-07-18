#!/usr/bin/env python3
"""Shared helpers for deterministic PhsarKhmer development seeding."""

from __future__ import annotations

import os
import random
import re
import sys
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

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

DEMO_RANDOM_SEED = 20260718


@dataclass(frozen=True)
class SeededVendor:
    """A persisted vendor plus the category used to build its catalog."""

    user: User
    specialty_slug: str


def build_engine_and_factory() -> tuple[AsyncEngine, async_sessionmaker[AsyncSession]]:
    engine = create_async_engine(settings.ASYNC_DATABASE_URL, echo=False)
    return engine, async_sessionmaker(engine, expire_on_commit=False)


def make_password_hash(plain_password: str) -> str:
    return hash_password(plain_password)


_SLUG_STRIP_RE = re.compile(r"[^a-z0-9]+")


def slugify(text: str) -> str:
    slug = _SLUG_STRIP_RE.sub("-", text.lower().strip())
    return slug.strip("-")


def round_money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def seeded_rng(key: str) -> random.Random:
    """Return a repeatable random generator for one logical seed record."""

    return random.Random(f"{DEMO_RANDOM_SEED}:{key}")


def random_price(rng: random.Random, low: float, high: float) -> Decimal:
    return round_money(Decimal(str(rng.uniform(low, high))))


def maybe_sale_price(
    rng: random.Random,
    base_price: Decimal,
    *,
    chance: float = 0.35,
) -> Decimal | None:
    if rng.random() > chance:
        return None
    discount = Decimal(str(rng.choice([0.10, 0.15, 0.20, 0.25, 0.30])))
    return round_money(base_price * (Decimal("1") - discount))


def unique_value(base: str, existing: set[str], *, separator: str = "-") -> str:
    if base not in existing:
        existing.add(base)
        return base
    counter = 2
    while f"{base}{separator}{counter}" in existing:
        counter += 1
    value = f"{base}{separator}{counter}"
    existing.add(value)
    return value


def unique_slug(base: str, existing: set[str]) -> str:
    return unique_value(base, existing)


def unique_sku(base: str, existing: set[str]) -> str:
    return unique_value(base.upper(), existing)


async def get_existing_user_emails(session: AsyncSession) -> set[str]:
    result = await session.execute(select(User.email))
    return set(result.scalars().all())


async def get_existing_usernames(session: AsyncSession) -> set[str]:
    result = await session.execute(select(User.username))
    return set(result.scalars().all())


async def get_existing_category_slugs(session: AsyncSession) -> set[str]:
    result = await session.execute(select(Category.slug))
    return set(result.scalars().all())


async def get_existing_product_slugs(session: AsyncSession) -> set[str]:
    result = await session.execute(select(Product.slug))
    return set(result.scalars().all())


async def get_existing_product_skus(session: AsyncSession) -> set[str]:
    result = await session.execute(select(Product.sku))
    return set(result.scalars().all())


async def get_existing_coupon_codes(session: AsyncSession) -> set[str]:
    result = await session.execute(select(Coupon.code))
    return set(result.scalars().all())


def step(message: str) -> None:
    print(f"  {message}")


def success(message: str) -> None:
    print(f"✅ {message}")
