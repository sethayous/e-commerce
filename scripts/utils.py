#!/usr/bin/env python3
"""
Shared helpers used by every seed_*.py script.

This is the one place that puts the repo root on sys.path so `app.*`
imports resolve. Every other seed script imports something from here
BEFORE importing anything from `app.*`, which guarantees the path is set
up first no matter which script is run directly.
"""

from __future__ import annotations

import os
import sys

# scripts/ sits one level below the repo root, so go up one directory.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config.settings import settings
from app.core.security.tokens import hash_password
from app.models.auth.user import User
from app.models.enums.user import UserRole

# Placeholder Unsplash images per category slug. Used by seed_categories.py
# (as each category's image_url) AND seed_products_data.py (as a product's
# fallback image) - shared here instead of duplicated or cross-imported.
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


def get_engine_and_factory() -> tuple[AsyncEngine, async_sessionmaker[AsyncSession]]:
    """
    Build a fresh async engine + session factory.

    Every script that can run standalone (python scripts/seed_admin.py, etc.)
    calls this once. seed_all.py also calls it once and reuses that single
    session for every sub-seeder, so the whole run commits together.
    """
    engine = create_async_engine(settings.ASYNC_DATABASE_URL, echo=False)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    return engine, factory


def print_step(message: str) -> None:
    """Consistent '  <emoji> message…' console output across all seeders."""
    print(f"  {message}")


def slugify(name: str) -> str:
    """Turn a human-readable name into a URL-friendly slug."""
    return name.lower().replace(" ", "-").replace('"', "").replace("'", "")


async def create_user(
    session: AsyncSession,
    *,
    email: str,
    username: str,
    password: str,
    full_name: str,
    role: UserRole,
) -> User:
    """
    Build one User row and add it to the session (does not flush/commit).

    Shared by seed_admin.py, seed_vendors_data.py and seed_customers_data.py
    so the User(...) construction only lives in one place.
    """
    user = User(
        email=email,
        username=username,
        hashed_password=hash_password(password),
        full_name=full_name,
        role=role,
        is_active=True,
        is_email_verified=True,
    )
    session.add(user)
    return user
