#!/usr/bin/env python3
"""
Seeds a fresh batch of customer accounts.

Like vendors, customers are *additive*: every run creates `count` (default
10) brand-new customer accounts on top of whatever already exists, using
sequentially numbered emails/usernames (customer001, customer002, ...) that
never collide with previous runs. All customers share one simple password
(CUSTOMER_PASSWORD) so they're easy to log into for testing.
"""

from __future__ import annotations

# --- Make the repo root importable (so `app.*` imports below resolve) -----
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import asyncio

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth.user import User
from app.models.enums.user import UserRole
from utils import (
    allocate_numbered_identity,
    build_engine_and_factory,
    get_existing_user_emails,
    get_existing_usernames,
    make_password_hash,
    random_person_name,
    step,
    success,
)

CUSTOMER_PASSWORD = "CustomerPass1"
CUSTOMER_EMAIL_DOMAIN = "example.com"
CUSTOMER_USERNAME_PREFIX = "customer"


async def seed_customers(session: AsyncSession, count: int = 10) -> list[User]:
    """Create `count` brand-new customer accounts and return them."""
    step(f"🧑‍🤝‍🧑 Creating {count} new customers…")

    existing_emails = await get_existing_user_emails(session)
    existing_usernames = await get_existing_usernames(session)

    customers: list[User] = []
    for _ in range(count):
        email, username = allocate_numbered_identity(
            CUSTOMER_USERNAME_PREFIX,
            CUSTOMER_EMAIL_DOMAIN,
            existing_emails,
            existing_usernames,
        )

        customer = User(
            email=email,
            username=username,
            hashed_password=make_password_hash(CUSTOMER_PASSWORD),
            full_name=random_person_name(),
            role=UserRole.CUSTOMER,
            is_active=True,
            is_email_verified=True,
        )
        session.add(customer)
        customers.append(customer)

    await session.flush()
    success(f"{count} customers created (all use password: {CUSTOMER_PASSWORD}).")
    return customers


async def _run_standalone() -> None:
    engine, factory = build_engine_and_factory()
    async with factory() as session:
        await seed_customers(session)
        await session.commit()
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(_run_standalone())
