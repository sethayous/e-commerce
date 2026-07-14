#!/usr/bin/env python3
"""
Seeds the fixed set of product categories.

Categories are "idempotent" data: there's always exactly one "Electronics"
category, so re-running this (directly, or via seed_all.py) must NOT create
a second copy. Each category is looked up by its slug first; only missing
ones get inserted, and the full slug -> Category map (existing + newly
created) is always returned so seed_products_data.py can rely on it.
"""

from __future__ import annotations

# --- Make the repo root importable (so `app.*` imports below resolve) -----
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import asyncio

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.catalog.category import Category
from utils import build_engine_and_factory, step, success

# Master list of categories. Order here also controls `sort_order`.
CATEGORIES: list[dict] = [
    {"name": "Electronics", "slug": "electronics", "emoji": "💻"},
    {"name": "Clothing", "slug": "clothing", "emoji": "👕"},
    {"name": "Books", "slug": "books", "emoji": "📚"},
    {"name": "Home & Garden", "slug": "home-garden", "emoji": "🏠"},
    {"name": "Sports", "slug": "sports", "emoji": "⚽"},
    {"name": "Beauty", "slug": "beauty", "emoji": "💄"},
    {"name": "Toys", "slug": "toys", "emoji": "🧸"},
    {"name": "Food & Grocery", "slug": "food-grocery", "emoji": "🍎"},
]

# Placeholder Unsplash images per category — reused both for the category
# thumbnail here and, in seed_products_data.py, as every product's primary
# image (kept identical to the URLs in the original seed_data.py so nothing
# that already worked in the app changes).
CATEGORY_IMAGES: dict[str, str] = {
    "electronics": "https://images.unsplash.com/photo-1498049794561-7780e7231661?w=800",
    "clothing": "https://images.unsplash.com/photo-1556905055-8f358a7a47b2?w=800",
    "books": "https://images.unsplash.com/photo-1512820790803-83ca734da794?w=800",
    "home-garden": "https://images.unsplash.com/photo-1484101403633-562f891dc89a?w=800",
    "sports": "https://images.unsplash.com/photo-1461896836934-ffe607ba8211?w=800",
    "beauty": "https://images.unsplash.com/photo-1596462502278-27bfdc403348?w=800",
    "toys": "https://images.unsplash.com/photo-1558618666-fcd25c85cd64?w=800",
    "food-grocery": "https://images.unsplash.com/photo-1518843875459-f738682238a6?w=800",
}


async def seed_categories(session: AsyncSession) -> dict[str, Category]:
    """Ensure every category in CATEGORIES exists; return slug -> Category."""
    step("📂 Checking categories…")

    result = await session.execute(select(Category))
    category_map: dict[str, Category] = {
        cat.slug: cat for cat in result.scalars().all()
    }

    created = 0
    for sort_order, cdata in enumerate(CATEGORIES):
        if cdata["slug"] in category_map:
            continue

        cat = Category(
            name=cdata["name"],
            slug=cdata["slug"],
            is_active=True,
            sort_order=sort_order,
            image_url=CATEGORY_IMAGES.get(cdata["slug"]),
        )
        session.add(cat)
        category_map[cdata["slug"]] = cat
        created += 1

    await session.flush()
    success(
        f"Categories ready ({created} created, {len(CATEGORIES) - created} already existed)."
    )
    return category_map


async def _run_standalone() -> None:
    engine, factory = build_engine_and_factory()
    async with factory() as session:
        await seed_categories(session)
        await session.commit()
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(_run_standalone())
