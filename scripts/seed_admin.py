#!/usr/bin/env python3
"""
Seeds the single platform admin account.

Standalone:  python scripts/seed_admin.py
As a module: from seed_admin import seed_admin, ADMIN_USER
"""

from __future__ import annotations

import asyncio

from sqlalchemy.ext.asyncio import AsyncSession

from utils import create_user, get_engine_and_factory, print_step

from app.models.auth.user import User
from app.models.enums.user import UserRole

ADMIN_USER = {
    "email": "admin@example.com",
    "username": "admin",
    "password": "AdminPass1",
    "full_name": "Platform Admin",
    "role": UserRole.ADMIN,
}


async def seed_admin(session: AsyncSession) -> User:
    """Create the single admin account and return it."""
    print_step("👤 Creating admin…")
    admin = await create_user(session, **ADMIN_USER)
    await session.flush()
    return admin


async def main() -> None:
    engine, factory = get_engine_and_factory()
    async with factory() as session:
        await seed_admin(session)
        await session.commit()
    await engine.dispose()
    print("✅ Admin seeded.")
    print(f"\n  Admin: {ADMIN_USER['email']} / {ADMIN_USER['password']}")


if __name__ == "__main__":
    asyncio.run(main())
