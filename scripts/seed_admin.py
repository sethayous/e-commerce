#!/usr/bin/env python3
"""Upsert the fixed development administrator account."""

from __future__ import annotations

import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth.user import User
from app.models.enums.user import UserRole
from utils import build_engine_and_factory, make_password_hash, step, success

ADMIN_USER = {
    "email": "admin@example.com",
    "username": "admin",
    "password": "AdminPass1",
    "full_name": "PhsarKhmer Platform Admin",
    "phone": "+855 10 000 001",
}


async def seed_admin(session: AsyncSession) -> User:
    step("👤 Upserting admin account…")
    result = await session.execute(
        select(User).where(User.email == ADMIN_USER["email"])
    )
    admin = result.scalar_one_or_none()
    created = admin is None
    if admin is None:
        admin = User(email=ADMIN_USER["email"], username=ADMIN_USER["username"])
        session.add(admin)

    admin.username = ADMIN_USER["username"]
    admin.hashed_password = make_password_hash(ADMIN_USER["password"])
    admin.full_name = ADMIN_USER["full_name"]
    admin.phone = ADMIN_USER["phone"]
    admin.role = UserRole.ADMIN
    admin.is_active = True
    admin.is_email_verified = True

    await session.flush()
    success(f"Admin {'created' if created else 'updated'} ({ADMIN_USER['email']}).")
    return admin


async def _run_standalone() -> None:
    engine, factory = build_engine_and_factory()
    async with factory() as session:
        await seed_admin(session)
        await session.commit()
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(_run_standalone())
