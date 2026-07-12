#!/usr/bin/env python3
"""
Seeds the product categories.

Standalone:  python scripts/seed_categories.py
As a module: from seed_categories import seed_categories, CATEGORIES
"""

from __future__ import annotations

import asyncio

from sqlalchemy.ext.asyncio import AsyncSession

from utils import CATEGORY_IMAGES, get_engine_and_factory, print_step

from app.models.catalog.category import Category

CATEGORIES = [
    {"name": "Electronics", "slug": "electronics", "emoji": "💻"},
    {"name": "Clothing", "slug": "clothing", "emoji": "👕"},
    {"name": "Books", "slug": "books", "emoji": "📚"},
    {"name": "Home & Garden", "slug": "home-garden", "emoji": "🏠"},
    {"name": "Sports", "slug": "sports", "emoji": "⚽"},
    {"name": "Beauty", "slug": "beauty", "emoji": "💄"},
    {"name": "Toys", "slug": "toys", "emoji": "🧸"},
    {"name": "Food & Grocery", "slug": "food-grocery", "emoji": "🍎"},
]


async def seed_categories(session: AsyncSession) -> dict[str, Category]:
    """Create all categories, return a {slug: Category} map so
    seed_products_data.py can look up the right category per product."""
    print_step("📂 Creating categories…")

    category_map: dict[str, Category] = {}
    for sort_order, cdata in enumerate(CATEGORIES):
        cat = Category(
            name=cdata["name"],
            slug=cdata["slug"],
            is_active=True,
            sort_order=sort_order,
            image_url=CATEGORY_IMAGES.get(cdata["slug"]),
        )
        session.add(cat)
        category_map[cdata["slug"]] = cat

    await session.flush()  # assigns PKs so products can FK to these
    return category_map


async def main() -> None:
    engine, factory = get_engine_and_factory()
    async with factory() as session:
        await seed_categories(session)
        await session.commit()
    await engine.dispose()
    print(f"✅ {len(CATEGORIES)} categories seeded.")


if __name__ == "__main__":
    asyncio.run(main())
