#!/usr/bin/env python3
"""Upsert the fixed PhsarKhmer product categories and local category artwork."""

from __future__ import annotations

import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.catalog.category import Category
from seed_assets import AssetRequest, ensure_assets
from utils import build_engine_and_factory, step, success

CATEGORIES: list[dict[str, str]] = [
    {
        "name": "Electronics",
        "slug": "electronics",
        "description": "Phones, computers, smart devices and everyday accessories.",
    },
    {
        "name": "Clothing",
        "slug": "clothing",
        "description": "Everyday apparel, traditional-inspired fashion and essentials.",
    },
    {
        "name": "Books",
        "slug": "books",
        "description": "Fiction, business, learning and personal development books.",
    },
    {
        "name": "Home & Garden",
        "slug": "home-garden",
        "description": "Furniture, home decoration, kitchen and gardening products.",
    },
    {
        "name": "Sports",
        "slug": "sports",
        "description": "Fitness, outdoor and sports equipment for active lifestyles.",
    },
    {
        "name": "Beauty",
        "slug": "beauty",
        "description": "Skincare, haircare, makeup and personal-care products.",
    },
    {
        "name": "Toys",
        "slug": "toys",
        "description": "Creative, educational and family-friendly toys.",
    },
    {
        "name": "Food & Grocery",
        "slug": "food-grocery",
        "description": "Pantry staples, snacks, beverages and fresh-market goods.",
    },
]

CATEGORY_IMAGES: dict[str, str] = {}


async def seed_categories(session: AsyncSession) -> dict[str, Category]:
    step("📂 Upserting categories and category images…")

    requests = [
        AssetRequest(
            kind="category",
            key=item["slug"],
            title=item["name"],
            subtitle="Shop the PhsarKhmer collection",
            query=f"{item['name']} products store",
            category_slug=item["slug"],
            width=1200,
            height=700,
        )
        for item in CATEGORIES
    ]
    CATEGORY_IMAGES.update(await ensure_assets(requests))

    result = await session.execute(select(Category))
    existing = {category.slug: category for category in result.scalars().all()}

    created = 0
    for sort_order, data in enumerate(CATEGORIES):
        category = existing.get(data["slug"])
        if category is None:
            category = Category(slug=data["slug"])
            session.add(category)
            existing[data["slug"]] = category
            created += 1
        category.name = data["name"]
        category.description = data["description"]
        category.is_active = True
        category.sort_order = sort_order
        category.image_url = CATEGORY_IMAGES[data["slug"]]

    await session.flush()
    success(
        f"Categories ready ({created} created, {len(CATEGORIES) - created} updated)."
    )
    return existing


async def _run_standalone() -> None:
    engine, factory = build_engine_and_factory()
    async with factory() as session:
        await seed_categories(session)
        await session.commit()
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(_run_standalone())
