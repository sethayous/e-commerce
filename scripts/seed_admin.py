#!/usr/bin/env python3
"""
Seeds the single platform admin account.

The admin is fixed, "one-time" data — there should only ever be one
admin@example.com. Re-running this (directly, or via seed_all.py) looks the
account up by email first and skips creation if it's already there.
"""

from __future__ import annotations

# --- Make the repo root importable (so `app.*` imports below resolve) -----
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import asyncio

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth.user import User
from app.models.enums.user import UserRole
from utils import build_engine_and_factory, make_password_hash, step, success

ADMIN_USER: dict = {
    "email": "admin@example.com",
    "username": "admin",
    "password": "AdminPass1",
    "full_name": "Platform Admin",
    "role": UserRole.ADMIN,
}


async def seed_admin(session: AsyncSession) -> User:
    """Return the admin User, creating it first if it doesn't exist yet."""
    step("👤 Checking admin account…")

    result = await session.execute(
        select(User).where(User.email == ADMIN_USER["email"])
    )
    existing = result.scalar_one_or_none()
    if existing is not None:
        success(f"Admin already exists ({ADMIN_USER['email']}).")
        return existing

    admin = User(
        email=ADMIN_USER["email"],
        username=ADMIN_USER["username"],
        hashed_password=make_password_hash(ADMIN_USER["password"]),
        full_name=ADMIN_USER["full_name"],
        role=ADMIN_USER["role"],
        is_active=True,
        is_email_verified=True,
    )
    session.add(admin)
    await session.flush()
    success(f"Admin created ({ADMIN_USER['email']}).")
    return admin


async def _run_standalone() -> None:
    engine, factory = build_engine_and_factory()
    async with factory() as session:
        await seed_admin(session)
        await session.commit()
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(_run_standalone())
