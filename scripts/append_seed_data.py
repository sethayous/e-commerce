#!/usr/bin/env python3
"""Append new, non-duplicated demo data to an existing PhsarKhmer database.

Unlike ``seed_all.py``, this script never resets, deletes, or updates existing
records. Every run finds the next available vendor/customer numbers and inserts
an additional batch.

Duplicate protection is case-insensitive and whitespace-normalized for:

* user full name
* username
* email
* vendor store name (stored in ``User.full_name`` for vendor accounts)

It also protects product names, product slugs, product SKUs, and variant SKUs.
Each new vendor receives a unique local store avatar, no KHQR image, and a
variant-rich catalog with one inventory row per purchasable combination.

Examples::

    # Default: 3 vendors, 6 customers, 5 products per new vendor
    docker compose exec api python scripts/append_seed_data.py

    # Custom batch
    docker compose exec api python scripts/append_seed_data.py \
        --vendors 5 --customers 10 --products-per-vendor 8

    # Validate and preview without committing
    docker compose exec api python scripts/append_seed_data.py --dry-run

Set ``SEED_DOWNLOAD_IMAGES=false`` to generate local SVG artwork immediately
without attempting remote photo downloads.
"""

from __future__ import annotations

import argparse
import asyncio
import itertools
import os
import re
import sys
from dataclasses import dataclass
from decimal import Decimal
from typing import Iterable

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth.address import Address
from app.models.auth.user import User
from app.models.catalog.category import Category
from app.models.catalog.product import Product
from app.models.catalog.product_image import ProductImage
from app.models.catalog.product_variant import ProductVariant
from app.models.enums.inventory import InventoryTransactionType
from app.models.enums.user import UserRole
from app.models.inventory.inventory import Inventory
from app.models.inventory.inventory_transaction import InventoryTransaction
from seed_assets import AssetRequest, ensure_assets
from seed_products_data import CATEGORY_THEMES, _modifier_for, _variant_axes
from utils import (
    build_engine_and_factory,
    make_password_hash,
    maybe_sale_price,
    random_price,
    round_money,
    seeded_rng,
    slugify,
    step,
    success,
)

DEFAULT_VENDOR_COUNT = 3
DEFAULT_CUSTOMER_COUNT = 6
DEFAULT_PRODUCTS_PER_VENDOR = 5
VENDOR_PASSWORD = os.getenv("APPEND_VENDOR_PASSWORD", "VendorPass1")
CUSTOMER_PASSWORD = os.getenv("APPEND_CUSTOMER_PASSWORD", "CustomerPass1")

_USERNAME_NUMBER_RE = re.compile(r"^(?:vendor|customer)(\d+)$", re.IGNORECASE)
_NON_ALNUM_RE = re.compile(r"[^A-Z0-9]+")
_WHITESPACE_RE = re.compile(r"\s+")

_STORE_PREFIXES = [
    "Bayon",
    "Mekong",
    "Tonle",
    "Angkor",
    "Lotus",
    "Sovann",
    "Kampuchea",
    "Bassac",
    "Bokor",
    "Cardamom",
    "Apsara",
    "Khmer",
]
_STORE_SUFFIXES = [
    "Market",
    "Collection",
    "Trading House",
    "Lifestyle Store",
    "Digital Shop",
    "Family Mart",
    "Select Store",
    "Corner",
    "Studio",
    "Emporium",
]

_GIVEN_NAMES = [
    "Chenda",
    "Davy",
    "Kunthea",
    "Makara",
    "Nary",
    "Pheakdey",
    "Rachana",
    "Sambath",
    "Sothea",
    "Veasna",
    "Sokun",
    "Malis",
    "Sreynich",
    "Vichet",
    "Borey",
]
_FAMILY_NAMES = [
    "Chhay",
    "Dy",
    "Eang",
    "Hak",
    "Kong",
    "Lay",
    "Meas",
    "Nhim",
    "Ros",
    "Sam",
    "Tep",
    "Yin",
]

_LOCATIONS = [
    ("Phnom Penh", "Phnom Penh", "12000"),
    ("Siem Reap", "Siem Reap", "17000"),
    ("Battambang", "Battambang", "02000"),
    ("Kampong Cham", "Kampong Cham", "03000"),
    ("Kampot", "Kampot", "07000"),
    ("Ta Khmau", "Kandal", "08000"),
    ("Kratie", "Kratie", "10000"),
    ("Pursat", "Pursat", "15000"),
    ("Poipet", "Banteay Meanchey", "01000"),
    ("Sihanoukville", "Preah Sihanouk", "18000"),
]


@dataclass(frozen=True)
class ExistingValues:
    user_names: set[str]
    usernames: set[str]
    emails: set[str]
    store_names: set[str]
    product_names: set[str]
    product_slugs: set[str]
    product_skus: set[str]
    variant_skus: set[str]


@dataclass(frozen=True)
class VendorCandidate:
    sequence: int
    username: str
    email: str
    store_name: str
    phone: str
    specialty_slug: str


@dataclass(frozen=True)
class CustomerCandidate:
    sequence: int
    username: str
    email: str
    full_name: str
    phone: str
    city: str
    state: str
    postal_code: str


@dataclass(frozen=True)
class VariantCandidate:
    name: str
    sku: str
    attributes: dict[str, str]
    price_modifier: Decimal
    quantity: int
    warehouse_location: str


@dataclass(frozen=True)
class ProductCandidate:
    vendor: User
    category: Category
    specialty_slug: str
    sequence: int
    name: str
    slug: str
    sku: str
    description: str
    short_description: str
    base_price: Decimal
    sale_price: Decimal | None
    weight_kg: Decimal
    attributes: dict[str, object]
    is_featured: bool
    view_count: int
    image_query: str
    variants: tuple[VariantCandidate, ...]


def _normalize(value: str | None) -> str:
    """Normalize values for human-friendly duplicate checking."""

    if not value:
        return ""
    return _WHITESPACE_RE.sub(" ", value.strip()).casefold()


def _sku_code(value: str) -> str:
    code = _NON_ALNUM_RE.sub("", value.upper())
    return code[:6] or "OPTION"


def _next_available_sequence(
    prefix: str,
    start: int,
    used_usernames: set[str],
    used_emails: set[str],
) -> int:
    sequence = max(1, start)
    while True:
        username = f"{prefix}{sequence:03d}"
        email = f"{username}@example.com"
        if (
            _normalize(username) not in used_usernames
            and _normalize(email) not in used_emails
        ):
            return sequence
        sequence += 1


def _max_existing_sequence(usernames: Iterable[str], prefix: str) -> int:
    highest = 0
    normalized_prefix = prefix.casefold()
    for username in usernames:
        match = _USERNAME_NUMBER_RE.fullmatch(username.strip())
        if not match or not username.casefold().startswith(normalized_prefix):
            continue
        highest = max(highest, int(match.group(1)))
    return highest


def _unique_human_value(base: str, used: set[str]) -> str:
    """Return a case-insensitively unique display value and reserve it."""

    candidate = _WHITESPACE_RE.sub(" ", base.strip())
    suffix = 2
    while _normalize(candidate) in used:
        candidate = f"{base.strip()} {suffix}"
        suffix += 1
    used.add(_normalize(candidate))
    return candidate


def _unique_machine_value(base: str, used: set[str], separator: str = "-") -> str:
    candidate = base.strip()
    suffix = 2
    while _normalize(candidate) in used:
        candidate = f"{base}{separator}{suffix}"
        suffix += 1
    used.add(_normalize(candidate))
    return candidate


def _unique_across_sets(base: str, *used_sets: set[str]) -> str:
    """Reserve one display value across every supplied normalized set."""

    candidate = _WHITESPACE_RE.sub(" ", base.strip())
    suffix = 2
    while any(_normalize(candidate) in used for used in used_sets):
        candidate = f"{base.strip()} {suffix}"
        suffix += 1
    normalized = _normalize(candidate)
    for used in used_sets:
        used.add(normalized)
    return candidate


async def _load_existing_values(session: AsyncSession) -> ExistingValues:
    user_result = await session.execute(
        select(User.full_name, User.username, User.email, User.role)
    )
    user_rows = list(user_result.all())

    product_result = await session.execute(
        select(Product.name, Product.slug, Product.sku)
    )
    product_rows = list(product_result.all())

    variant_result = await session.execute(select(ProductVariant.sku))
    variant_skus = {_normalize(value) for value in variant_result.scalars().all()}

    return ExistingValues(
        user_names={_normalize(row.full_name) for row in user_rows},
        usernames={_normalize(row.username) for row in user_rows},
        emails={_normalize(row.email) for row in user_rows},
        store_names={
            _normalize(row.full_name)
            for row in user_rows
            if row.role == UserRole.VENDOR
        },
        product_names={_normalize(row.name) for row in product_rows},
        product_slugs={_normalize(row.slug) for row in product_rows},
        product_skus={_normalize(row.sku) for row in product_rows},
        variant_skus=variant_skus,
    )


async def _load_categories(session: AsyncSession) -> dict[str, Category]:
    result = await session.execute(select(Category).where(Category.is_active.is_(True)))
    category_map = {category.slug: category for category in result.scalars().all()}
    missing = set(CATEGORY_THEMES) - set(category_map)
    if missing:
        raise RuntimeError(
            "Missing required categories: "
            f"{', '.join(sorted(missing))}. Run scripts/seed_all.py first."
        )
    return category_map


def _build_vendor_candidates(
    count: int,
    existing: ExistingValues,
) -> list[VendorCandidate]:
    used_user_names = set(existing.user_names)
    used_usernames = set(existing.usernames)
    used_emails = set(existing.emails)
    used_store_names = set(existing.store_names)

    raw_existing_usernames = set(existing.usernames)
    next_sequence = _max_existing_sequence(raw_existing_usernames, "vendor") + 1
    categories = tuple(CATEGORY_THEMES)
    candidates: list[VendorCandidate] = []

    for offset in range(count):
        sequence = _next_available_sequence(
            "vendor", next_sequence, used_usernames, used_emails
        )
        username = f"vendor{sequence:03d}"
        email = f"{username}@example.com"

        base_store_name = (
            f"{_STORE_PREFIXES[(sequence - 1) % len(_STORE_PREFIXES)]} "
            f"{_STORE_SUFFIXES[((sequence - 1) // len(_STORE_PREFIXES)) % len(_STORE_SUFFIXES)]}"
        )
        # In the current schema, the vendor's full_name is also the store name,
        # so it must be unique in both the user-name and store-name namespaces.
        store_name = _unique_across_sets(
            base_store_name, used_store_names, used_user_names
        )
        used_usernames.add(_normalize(username))
        used_emails.add(_normalize(email))

        candidates.append(
            VendorCandidate(
                sequence=sequence,
                username=username,
                email=email,
                store_name=store_name,
                phone=f"+855 10 {sequence % 1000:03d} {sequence % 10000:04d}",
                specialty_slug=categories[(sequence - 1) % len(categories)],
            )
        )
        next_sequence = sequence + 1

    return candidates


def _build_customer_candidates(
    count: int,
    existing: ExistingValues,
    *,
    reserved_user_names: Iterable[str] = (),
) -> list[CustomerCandidate]:
    used_names = set(existing.user_names)
    used_names.update(_normalize(value) for value in reserved_user_names)
    used_usernames = set(existing.usernames)
    used_emails = set(existing.emails)

    raw_existing_usernames = set(existing.usernames)
    next_sequence = _max_existing_sequence(raw_existing_usernames, "customer") + 1
    candidates: list[CustomerCandidate] = []

    for _ in range(count):
        sequence = _next_available_sequence(
            "customer", next_sequence, used_usernames, used_emails
        )
        username = f"customer{sequence:03d}"
        email = f"{username}@example.com"
        given = _GIVEN_NAMES[(sequence - 1) % len(_GIVEN_NAMES)]
        family = _FAMILY_NAMES[
            ((sequence - 1) // len(_GIVEN_NAMES)) % len(_FAMILY_NAMES)
        ]
        full_name = _unique_human_value(f"{given} {family}", used_names)
        city, state, postal_code = _LOCATIONS[(sequence - 1) % len(_LOCATIONS)]

        used_usernames.add(_normalize(username))
        used_emails.add(_normalize(email))
        candidates.append(
            CustomerCandidate(
                sequence=sequence,
                username=username,
                email=email,
                full_name=full_name,
                phone=f"+855 12 {sequence % 1000:03d} {sequence % 10000:04d}",
                city=city,
                state=state,
                postal_code=postal_code,
            )
        )
        next_sequence = sequence + 1

    return candidates


async def _insert_vendors(
    session: AsyncSession,
    candidates: list[VendorCandidate],
) -> list[tuple[User, VendorCandidate]]:
    if not candidates:
        return []

    avatar_urls = await ensure_assets(
        [
            AssetRequest(
                kind="vendor",
                key=candidate.username,
                title=candidate.store_name,
                subtitle="Verified PhsarKhmer Store",
                query=f"{candidate.specialty_slug} retail store",
                category_slug=candidate.specialty_slug,
                width=720,
                height=720,
            )
            for candidate in candidates
        ]
    )

    created: list[tuple[User, VendorCandidate]] = []
    for candidate in candidates:
        vendor = User(
            email=candidate.email,
            username=candidate.username,
            hashed_password=make_password_hash(VENDOR_PASSWORD),
            full_name=candidate.store_name,
            phone=candidate.phone,
            role=UserRole.VENDOR,
            is_active=True,
            is_email_verified=True,
            avatar_url=avatar_urls[candidate.username],
            aba_qr_url=None,
        )
        session.add(vendor)
        created.append((vendor, candidate))

    await session.flush()
    return created


async def _insert_customers(
    session: AsyncSession,
    candidates: list[CustomerCandidate],
) -> list[User]:
    customers: list[User] = []
    for candidate in candidates:
        customer = User(
            email=candidate.email,
            username=candidate.username,
            hashed_password=make_password_hash(CUSTOMER_PASSWORD),
            full_name=candidate.full_name,
            phone=candidate.phone,
            role=UserRole.CUSTOMER,
            is_active=True,
            is_email_verified=True,
        )
        customer.addresses.append(
            Address(
                label="Home",
                full_name=candidate.full_name,
                phone=candidate.phone,
                address_line1=f"House {candidate.sequence}, Street {200 + candidate.sequence}",
                address_line2="Sangkat Demo",
                city=candidate.city,
                state=candidate.state,
                country="KH",
                postal_code=candidate.postal_code,
                is_default=True,
            )
        )
        session.add(customer)
        customers.append(customer)

    await session.flush()
    return customers


def _build_variant_candidates(
    *,
    product_sku: str,
    category_slug: str,
    noun: str,
    unique_key: str,
    existing_variant_skus: set[str],
) -> tuple[VariantCandidate, ...]:
    axes = _variant_axes(category_slug, noun, unique_key)
    rng = seeded_rng(f"append-variants:{unique_key}")
    variants: list[VariantCandidate] = []

    for position, values in enumerate(
        itertools.product(*(options for _, options in axes)), start=1
    ):
        attributes = {
            axis_name: value for (axis_name, _), value in zip(axes, values, strict=True)
        }
        suffix = "-".join(_sku_code(value) for value in values)
        variant_sku = _unique_machine_value(
            f"{product_sku}-{suffix}", existing_variant_skus
        )
        variants.append(
            VariantCandidate(
                name=" / ".join(values),
                sku=variant_sku,
                attributes=attributes,
                price_modifier=_modifier_for(attributes),
                quantity=rng.randint(18, 90),
                warehouse_location=(
                    f"AP-{category_slug[:2].upper()}-"
                    f"{(position - 1) // 10 + 1:02d}-{position:02d}"
                ),
            )
        )
    return tuple(variants)


def _build_product_candidates(
    vendors: list[tuple[User, VendorCandidate]],
    category_map: dict[str, Category],
    products_per_vendor: int,
    existing: ExistingValues,
) -> list[ProductCandidate]:
    used_names = set(existing.product_names)
    used_slugs = set(existing.product_slugs)
    used_product_skus = set(existing.product_skus)
    used_variant_skus = set(existing.variant_skus)
    candidates: list[ProductCandidate] = []

    for vendor, vendor_candidate in vendors:
        theme = CATEGORY_THEMES[vendor_candidate.specialty_slug]
        category = category_map[vendor_candidate.specialty_slug]
        for local_index in range(1, products_per_vendor + 1):
            noun_index = (vendor_candidate.sequence + local_index - 2) % len(
                theme["nouns"]
            )
            noun = theme["nouns"][noun_index]
            rng = seeded_rng(
                f"append-product:{vendor_candidate.username}:{local_index}"
            )
            brand = theme["brands"][rng.randrange(len(theme["brands"]))]
            collection_number = (
                (vendor_candidate.sequence - 1) // len(theme["nouns"])
            ) + 1
            base_name = (
                noun
                if vendor_candidate.specialty_slug == "books"
                else f"{brand} {noun}"
            )
            product_name = _unique_human_value(
                f"{base_name} Collection {collection_number}", used_names
            )
            base_sku = (
                f"APP-V{vendor_candidate.sequence:03d}-"
                f"{theme['code']}-{local_index:02d}"
            )
            product_sku = _unique_machine_value(base_sku, used_product_skus)
            product_slug = _unique_machine_value(
                slugify(f"{vendor_candidate.username}-{product_name}"), used_slugs
            )
            unique_key = f"{vendor_candidate.username}:{local_index}:{product_slug}"
            axes = _variant_axes(vendor_candidate.specialty_slug, noun, unique_key)
            variants = _build_variant_candidates(
                product_sku=product_sku,
                category_slug=vendor_candidate.specialty_slug,
                noun=noun,
                unique_key=unique_key,
                existing_variant_skus=used_variant_skus,
            )
            base_price = random_price(rng, *theme["price"])
            attributes: dict[str, object] = {
                "Brand": brand,
                "Store": vendor_candidate.store_name,
                "Origin": "PhsarKhmer Append Demo Catalog",
                "Variant Options": {name: options for name, options in axes},
                "Warranty": (
                    "1 Year"
                    if vendor_candidate.specialty_slug == "electronics"
                    else "7-day marketplace return support"
                ),
            }
            short_description = (
                f"{product_name} with selectable "
                f"{', '.join(axis_name for axis_name, _ in axes)} options."
            )
            description = (
                f"{product_name} is an appended product from "
                f"{vendor_candidate.store_name}. Choose the exact "
                f"{', '.join(axis_name.lower() for axis_name, _ in axes)} "
                "combination before adding the item to the cart. Each combination "
                "has a unique SKU, price modifier, and inventory quantity."
            )
            candidates.append(
                ProductCandidate(
                    vendor=vendor,
                    category=category,
                    specialty_slug=vendor_candidate.specialty_slug,
                    sequence=local_index,
                    name=product_name,
                    slug=product_slug,
                    sku=product_sku,
                    description=description,
                    short_description=short_description,
                    base_price=base_price,
                    sale_price=maybe_sale_price(rng, base_price),
                    weight_kg=round_money(Decimal(str(rng.uniform(0.15, 4.8)))),
                    attributes=attributes,
                    is_featured=(local_index == 1 or rng.random() < 0.15),
                    view_count=rng.randint(0, 350),
                    image_query=f"{noun} product photography",
                    variants=variants,
                )
            )

    return candidates


async def _insert_products(
    session: AsyncSession,
    candidates: list[ProductCandidate],
) -> tuple[int, int]:
    if not candidates:
        return 0, 0

    image_urls = await ensure_assets(
        [
            AssetRequest(
                kind="product",
                key=candidate.slug,
                title=candidate.name,
                subtitle=candidate.vendor.full_name,
                query=candidate.image_query,
                category_slug=candidate.specialty_slug,
            )
            for candidate in candidates
        ]
    )

    variant_count = 0
    for candidate in candidates:
        product = Product(
            vendor_id=candidate.vendor.id,
            category_id=candidate.category.id,
            name=candidate.name,
            slug=candidate.slug,
            description=candidate.description,
            short_description=candidate.short_description,
            base_price=candidate.base_price,
            sale_price=candidate.sale_price,
            sku=candidate.sku,
            weight_kg=candidate.weight_kg,
            is_active=True,
            is_featured=candidate.is_featured,
            meta_title=f"{candidate.name} | {candidate.vendor.full_name}",
            meta_description=candidate.short_description,
            attributes=candidate.attributes,
            average_rating=Decimal("0.00"),
            review_count=0,
            view_count=candidate.view_count,
        )
        product.images.append(
            ProductImage(
                url=image_urls[candidate.slug],
                alt_text=f"{candidate.name} sold by {candidate.vendor.full_name}",
                sort_order=0,
                is_primary=True,
            )
        )
        session.add(product)
        await session.flush()

        for variant_candidate in candidate.variants:
            variant = ProductVariant(
                product=product,
                name=variant_candidate.name,
                sku=variant_candidate.sku,
                price_modifier=variant_candidate.price_modifier,
                attributes=variant_candidate.attributes,
                is_active=True,
            )
            inventory = Inventory(
                variant=variant,
                quantity_on_hand=variant_candidate.quantity,
                quantity_reserved=0,
                reorder_point=max(5, variant_candidate.quantity // 5),
                reorder_quantity=max(12, variant_candidate.quantity // 2),
                warehouse_location=variant_candidate.warehouse_location,
            )
            session.add_all([variant, inventory])
            await session.flush()
            session.add(
                InventoryTransaction(
                    inventory_id=inventory.id,
                    quantity=variant_candidate.quantity,
                    transaction_type=InventoryTransactionType.INITIAL_STOCK,
                    reference=f"APPEND-{variant_candidate.sku}"[:100],
                    notes="Initial stock created by append_seed_data.py.",
                    performed_by=candidate.vendor.id,
                )
            )
            variant_count += 1

    await session.flush()
    return len(candidates), variant_count


def _print_preview(
    vendors: list[VendorCandidate],
    customers: list[CustomerCandidate],
    products_per_vendor: int,
) -> None:
    print("\nAppend preview")
    print("-" * 72)
    for candidate in vendors:
        print(
            f"Vendor  {candidate.username:<14} {candidate.email:<30} "
            f"store={candidate.store_name}"
        )
    for candidate in customers:
        print(
            f"Customer {candidate.username:<12} {candidate.email:<30} "
            f"name={candidate.full_name}"
        )
    print("-" * 72)
    print(
        f"Would append {len(vendors)} vendors, {len(customers)} customers, "
        f"and {len(vendors) * products_per_vendor} products."
    )


async def append_seed_data(
    *,
    vendor_count: int,
    customer_count: int,
    products_per_vendor: int,
    dry_run: bool,
) -> None:
    if vendor_count < 0 or customer_count < 0 or products_per_vendor < 0:
        raise ValueError("Counts cannot be negative.")
    if products_per_vendor > 25:
        raise ValueError(
            "--products-per-vendor is limited to 25 to prevent accidental huge batches."
        )
    if vendor_count == 0 and products_per_vendor > 0:
        step("No new vendors requested; no new products will be created.")

    engine, factory = build_engine_and_factory()
    try:
        async with factory() as session:
            existing = await _load_existing_values(session)
            category_map = await _load_categories(session)
            vendor_candidates = _build_vendor_candidates(vendor_count, existing)
            customer_candidates = _build_customer_candidates(
                customer_count,
                existing,
                reserved_user_names=(
                    candidate.store_name for candidate in vendor_candidates
                ),
            )

            if dry_run:
                _print_preview(
                    vendor_candidates, customer_candidates, products_per_vendor
                )
                await session.rollback()
                return

            step(
                "🔎 Checked existing names, usernames, emails, store names, "
                "product names, slugs, and SKUs for duplicates."
            )
            vendors = await _insert_vendors(session, vendor_candidates)
            customers = await _insert_customers(session, customer_candidates)
            product_candidates = _build_product_candidates(
                vendors,
                category_map,
                products_per_vendor,
                existing,
            )
            product_count, variant_count = await _insert_products(
                session, product_candidates
            )
            await session.commit()

            success(
                f"Appended {len(vendors)} vendors, {len(customers)} customers, "
                f"{product_count} products, and {variant_count} variants."
            )
    except IntegrityError as exc:
        raise RuntimeError(
            "The append transaction was rolled back because another process "
            "inserted a conflicting unique value. Run the script again so it "
            "can calculate the next available names and identifiers."
        ) from exc
    finally:
        await engine.dispose()

    print("\nNew account password defaults:")
    print(f"  Vendors:  {VENDOR_PASSWORD}")
    print(f"  Customers: {CUSTOMER_PASSWORD}")
    print("  Vendor KHQR images: intentionally empty")
    print("\nReindex Elasticsearch after appending products:")
    print(
        "  docker compose exec api python scripts/setup_elasticsearch.py "
        "--init --reindex"
    )


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--vendors",
        type=int,
        default=DEFAULT_VENDOR_COUNT,
        help=f"Number of new vendors to append (default: {DEFAULT_VENDOR_COUNT}).",
    )
    parser.add_argument(
        "--customers",
        type=int,
        default=DEFAULT_CUSTOMER_COUNT,
        help=f"Number of new customers to append (default: {DEFAULT_CUSTOMER_COUNT}).",
    )
    parser.add_argument(
        "--products-per-vendor",
        type=int,
        default=DEFAULT_PRODUCTS_PER_VENDOR,
        help=(
            "Number of variant-rich products for each newly created vendor "
            f"(default: {DEFAULT_PRODUCTS_PER_VENDOR}, maximum: 25)."
        ),
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show the next batch without writing anything to the database.",
    )
    return parser.parse_args()


if __name__ == "__main__":
    arguments = _parse_args()
    asyncio.run(
        append_seed_data(
            vendor_count=arguments.vendors,
            customer_count=arguments.customers,
            products_per_vendor=arguments.products_per_vendor,
            dry_run=arguments.dry_run,
        )
    )
