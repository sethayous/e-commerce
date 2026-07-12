#!/usr/bin/env python3
"""
Seeds 10 customer accounts.

Standalone:  python scripts/seed_customers_data.py
As a module: from seed_customers_data import seed_customers, CUSTOMERS
"""

from __future__ import annotations

import asyncio

from sqlalchemy.ext.asyncio import AsyncSession

from utils import create_user, get_engine_and_factory, print_step

from app.models.auth.user import User
from app.models.enums.user import UserRole

# All 10 customers share one password for easy testing. Dev seed data only.
CUSTOMER_PASSWORD = "CustomerPass1"

CUSTOMERS = [
    {"email": "customer@example.com", "username": "john_doe", "password": CUSTOMER_PASSWORD, "full_name": "John Doe", "role": UserRole.CUSTOMER},
    {"email": "jane.smith@example.com", "username": "jane_smith", "password": CUSTOMER_PASSWORD, "full_name": "Jane Smith", "role": UserRole.CUSTOMER},
    {"email": "michael.johnson@example.com", "username": "michael_johnson", "password": CUSTOMER_PASSWORD, "full_name": "Michael Johnson", "role": UserRole.CUSTOMER},
    {"email": "emily.davis@example.com", "username": "emily_davis", "password": CUSTOMER_PASSWORD, "full_name": "Emily Davis", "role": UserRole.CUSTOMER},
    {"email": "chris.wilson@example.com", "username": "chris_wilson", "password": CUSTOMER_PASSWORD, "full_name": "Chris Wilson", "role": UserRole.CUSTOMER},
    {"email": "sarah.brown@example.com", "username": "sarah_brown", "password": CUSTOMER_PASSWORD, "full_name": "Sarah Brown", "role": UserRole.CUSTOMER},
    {"email": "david.miller@example.com", "username": "david_miller", "password": CUSTOMER_PASSWORD, "full_name": "David Miller", "role": UserRole.CUSTOMER},
    {"email": "laura.garcia@example.com", "username": "laura_garcia", "password": CUSTOMER_PASSWORD, "full_name": "Laura Garcia", "role": UserRole.CUSTOMER},
    {"email": "james.martinez@example.com", "username": "james_martinez", "password": CUSTOMER_PASSWORD, "full_name": "James Martinez", "role": UserRole.CUSTOMER},
    {"email": "olivia.anderson@example.com", "username": "olivia_anderson", "password": CUSTOMER_PASSWORD, "full_name": "Olivia Anderson", "role": UserRole.CUSTOMER},
]


async def seed_customers(session: AsyncSession) -> list[User]:
    """Create all 10 customer accounts and return them."""
    print_step("🧑‍🤝‍🧑 Creating customers…")
    customers = [await create_user(session, **cdata) for cdata in CUSTOMERS]
    await session.flush()
    return customers


async def main() -> None:
    engine, factory = get_engine_and_factory()
    async with factory() as session:
        await seed_customers(session)
        await session.commit()
    await engine.dispose()
    print(f"✅ {len(CUSTOMERS)} customers seeded.")
    print(f"\n  Example customer login: {CUSTOMERS[0]['email']} / {CUSTOMER_PASSWORD}")
    print("  (same password for all 10 customers)")


if __name__ == "__main__":
    asyncio.run(main())
