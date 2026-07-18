#!/usr/bin/env python3
"""Upsert ten deterministic customer accounts and editable saved addresses."""

from __future__ import annotations

import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.auth.address import Address
from app.models.auth.user import User
from app.models.enums.user import UserRole
from utils import build_engine_and_factory, make_password_hash, step, success

CUSTOMER_PASSWORD = "CustomerPass1"

_CUSTOMER_NAMES = [
    "Sokha Chan",
    "Dara Lim",
    "Sophea Heng",
    "Vannak Chea",
    "Sreypov Kim",
    "Rithy Touch",
    "Sovannary Keo",
    "Piseth Ouk",
    "Bopha Sin",
    "Mony Rath",
]

_CUSTOMER_CITIES = [
    ("Phnom Penh", "Phnom Penh", "12000"),
    ("Siem Reap", "Siem Reap", "17000"),
    ("Battambang", "Battambang", "02000"),
    ("Kampong Cham", "Kampong Cham", "03000"),
    ("Sihanoukville", "Preah Sihanouk", "18000"),
    ("Ta Khmau", "Kandal", "08000"),
    ("Kampot", "Kampot", "07000"),
    ("Poipet", "Banteay Meanchey", "01000"),
    ("Pursat", "Pursat", "15000"),
    ("Kratie", "Kratie", "10000"),
]


def _customer_specs() -> list[dict]:
    specs: list[dict] = []
    for index, (name, location) in enumerate(
        zip(_CUSTOMER_NAMES, _CUSTOMER_CITIES, strict=True), start=1
    ):
        city, state, postal_code = location
        username = f"customer{index:03d}"
        phone = f"+855 12 20{index:02d} {index:03d}"
        specs.append(
            {
                "username": username,
                "email": f"{username}@example.com",
                "full_name": name,
                "phone": phone,
                "addresses": [
                    {
                        "label": "Home",
                        "full_name": name,
                        "phone": phone,
                        "address_line1": f"House {10 + index}, Street {100 + index}",
                        "address_line2": "Sangkat Demo",
                        "city": city,
                        "state": state,
                        "country": "KH",
                        "postal_code": postal_code,
                        "is_default": True,
                    },
                    {
                        "label": "Work",
                        "full_name": name,
                        "phone": phone,
                        "address_line1": f"Office {index}, Monivong Business Center",
                        "address_line2": None,
                        "city": "Phnom Penh",
                        "state": "Phnom Penh",
                        "country": "KH",
                        "postal_code": "12000",
                        "is_default": False,
                    },
                ],
            }
        )
    return specs


CUSTOMER_SPECS = _customer_specs()


async def seed_customers(session: AsyncSession, count: int = 10) -> list[User]:
    if count != len(CUSTOMER_SPECS):
        raise ValueError(
            f"The deterministic demo dataset defines exactly {len(CUSTOMER_SPECS)} customers."
        )

    step("🧑‍🤝‍🧑 Upserting customer accounts and addresses…")
    result = await session.execute(
        select(User)
        .where(
            or_(
                User.email.in_([spec["email"] for spec in CUSTOMER_SPECS]),
                User.username.in_([spec["username"] for spec in CUSTOMER_SPECS]),
            )
        )
        .options(selectinload(User.addresses))
    )
    matched_users = list(result.scalars().unique().all())
    by_email = {user.email: user for user in matched_users}
    by_username = {user.username: user for user in matched_users}

    customers: list[User] = []
    created = 0
    for spec in CUSTOMER_SPECS:
        customer = by_email.get(spec["email"]) or by_username.get(spec["username"])
        if customer is None:
            customer = User(email=spec["email"], username=spec["username"])
            session.add(customer)
            created += 1

        customer.username = spec["username"]
        customer.hashed_password = make_password_hash(CUSTOMER_PASSWORD)
        customer.full_name = spec["full_name"]
        customer.phone = spec["phone"]
        customer.role = UserRole.CUSTOMER
        customer.is_active = True
        customer.is_email_verified = True

        addresses_by_label = {address.label: address for address in customer.addresses}
        for address_data in spec["addresses"]:
            address = addresses_by_label.get(address_data["label"])
            if address is None:
                address = Address(user=customer, label=address_data["label"])
                session.add(address)
            for field, value in address_data.items():
                setattr(address, field, value)

        customers.append(customer)

    await session.flush()
    success(
        f"Customers ready ({created} created, {len(customers) - created} updated; "
        f"{len(customers) * 2} addresses available)."
    )
    return customers


async def _run_standalone() -> None:
    engine, factory = build_engine_and_factory()
    async with factory() as session:
        await seed_customers(session)
        await session.commit()
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(_run_standalone())
