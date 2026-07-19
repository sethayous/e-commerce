#!/usr/bin/env python3
"""Upsert a deterministic, variant-rich catalog for every demo vendor.

Each product receives a unique local image and multiple purchasable variants.
Variant attributes are real option dimensions (for example Color and Size),
with one inventory row per combination. Existing seed variants are updated in
place so rerunning the script does not break cart or order references.
"""

from __future__ import annotations

import asyncio
import itertools
import os
import re
import sys
from dataclasses import dataclass
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.catalog.category import Category
from app.models.catalog.product import Product
from app.models.catalog.product_image import ProductImage
from app.models.catalog.product_variant import ProductVariant
from app.models.enums.inventory import InventoryTransactionType
from app.models.inventory.inventory import Inventory
from app.models.inventory.inventory_transaction import InventoryTransaction
from seed_assets import AssetRequest, ensure_assets
from utils import (
    SeededVendor,
    build_engine_and_factory,
    maybe_sale_price,
    random_price,
    round_money,
    seeded_rng,
    slugify,
    step,
    success,
)

PRODUCTS_PER_VENDOR = 10

CATEGORY_THEMES: dict[str, dict] = {
    "electronics": {
        "code": "ELEC",
        "price": (24.0, 420.0),
        "brands": ["SokTech", "Angkor Digital", "MekongGear", "NovaKH"],
        "nouns": [
            "Wireless Earbuds",
            "Mechanical Keyboard",
            "Gaming Mouse",
            "Bluetooth Speaker",
            "Smart Watch",
            "Portable Power Bank",
            "4K Webcam",
            "Noise-Cancelling Headphones",
            "Wireless Charger",
            "Home Security Camera",
            "Smart LED Light Strip",
            "USB-C Hub",
            "Fitness Tracker",
            "Portable SSD",
            "Mini Projector",
            "Tablet Stand",
            "Wi-Fi Router",
            "Action Camera",
            "Laptop Cooling Pad",
            "Smart Doorbell",
        ],
    },
    "clothing": {
        "code": "CLOT",
        "price": (12.0, 95.0),
        "brands": ["Mekong Wear", "Silk Road", "Tonle Apparel", "Sovann Style"],
        "nouns": [
            "Classic Cotton T-Shirt",
            "Oversized Graphic T-Shirt",
            "Polo Shirt",
            "Oxford Shirt",
            "Linen Shirt",
            "Denim Jacket",
            "Lightweight Hoodie",
            "Crewneck Sweatshirt",
            "Cargo Pants",
            "Slim Chino Pants",
            "Straight Jeans",
            "Pleated Skirt",
            "Summer Dress",
            "Casual Blazer",
            "Training Shorts",
            "Traditional-Inspired Shirt",
            "Everyday Cardigan",
            "Workwear Jacket",
            "Relaxed Joggers",
            "Long-Sleeve Tee",
        ],
    },
    "books": {
        "code": "BOOK",
        "price": (8.0, 32.0),
        "brands": ["Mekong Press", "Angkor Books", "Tonle Publishing"],
        "nouns": [
            "The Quiet River",
            "Modern Cambodian Entrepreneurship",
            "Practical Machine Learning",
            "The Hidden Temple",
            "Leadership With Purpose",
            "The Digital Marketplace",
            "Stories From The Mekong",
            "Clean Python Architecture",
            "Mindful Productivity",
            "The Last Monsoon",
        ],
    },
    "home-garden": {
        "code": "HOME",
        "price": (9.0, 180.0),
        "brands": ["Tonle Living", "Lotus Home", "Bamboo & Clay"],
        "nouns": [
            "Bamboo Table Lamp",
            "Cotton Cushion Set",
            "Ceramic Vase",
            "Wooden Serving Tray",
            "Indoor Plant Stand",
            "Woven Storage Basket",
            "Non-Stick Cookware Set",
            "Minimal Wall Clock",
            "Garden Watering Can",
            "Soft Bed Linen Set",
        ],
    },
    "sports": {
        "code": "SPRT",
        "price": (10.0, 160.0),
        "brands": ["KhmerFit", "Mekong Active", "Peak Cambodia"],
        "nouns": [
            "Training Shoes",
            "Yoga Mat",
            "Adjustable Dumbbell",
            "Running Shorts",
            "Football Jersey",
            "Resistance Band Set",
            "Cycling Helmet",
            "Sports Water Bottle",
            "Badminton Racket",
            "Gym Training Gloves",
        ],
    },
    "beauty": {
        "code": "BEAU",
        "price": (6.0, 78.0),
        "brands": ["Lotus Glow", "Srey Beauty", "Mekong Botanics"],
        "nouns": [
            "Hydrating Face Serum",
            "Daily Sunscreen",
            "Nourishing Hair Oil",
            "Gentle Facial Cleanser",
            "Matte Lip Color",
            "Brightening Body Lotion",
            "Repair Hair Mask",
            "Refreshing Face Mist",
            "Moisturizing Night Cream",
            "Exfoliating Body Scrub",
        ],
    },
    "toys": {
        "code": "TOYS",
        "price": (5.0, 85.0),
        "brands": ["WonderKids", "Little Angkor", "Bright Minds"],
        "nouns": [
            "Building Block Set",
            "Wooden Puzzle",
            "Remote Control Car",
            "Creative Art Kit",
            "Science Experiment Kit",
            "Soft Animal Plush",
            "Learning Alphabet Board",
            "Magnetic Tile Set",
            "Family Board Game",
            "Mini Kitchen Play Set",
        ],
    },
    "food-grocery": {
        "code": "FOOD",
        "price": (2.5, 45.0),
        "brands": ["FreshHarvest", "Mekong Pantry", "Khmer Kitchen"],
        "nouns": [
            "Cambodian Jasmine Rice",
            "Roasted Cashew Nuts",
            "Dried Mango Snacks",
            "Premium Kampot Pepper",
            "Organic Palm Sugar",
            "Traditional Coffee Beans",
            "Herbal Lemongrass Tea",
            "Natural Coconut Oil",
            "Mixed Tropical Fruit Box",
            "Spicy Rice Cracker Pack",
        ],
    },
}


@dataclass(frozen=True)
class VariantSeed:
    name: str
    sku: str
    attributes: dict[str, str]
    price_modifier: Decimal
    quantity: int
    warehouse_location: str


@dataclass(frozen=True)
class ProductSeed:
    vendor: SeededVendor
    category: Category
    index: int
    name: str
    slug: str
    sku: str
    description: str
    short_description: str
    base_price: Decimal
    sale_price: Decimal | None
    weight_kg: Decimal
    attributes: dict
    is_featured: bool
    view_count: int
    image_query: str
    variants: tuple[VariantSeed, ...]


def _code(value: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", value.upper())[:5] or "OPT"


def _variant_axes(
    category_slug: str, noun: str, key: str
) -> list[tuple[str, list[str]]]:
    rng = seeded_rng(f"variant-axes:{key}")
    colors = rng.sample(
        ["Black", "White", "Red", "Blue", "Green", "Beige", "Gray", "Pink"],
        3,
    )
    if category_slug == "clothing":
        return [("Color", colors), ("Size", ["S", "M", "L", "XL"])]
    if category_slug == "electronics":
        if any(word in noun for word in ("SSD", "Power Bank", "Router")):
            return [("Color", colors[:2]), ("Capacity", ["128GB", "256GB", "512GB"])]
        return [("Color", colors), ("Model", ["Standard", "Pro"])]
    if category_slug == "books":
        return [
            ("Format", ["Paperback", "Hardcover"]),
            ("Language", ["English", "Khmer"]),
        ]
    if category_slug == "home-garden":
        return [("Color", colors[:2]), ("Size", ["Small", "Medium", "Large"])]
    if category_slug == "sports":
        return [("Color", colors[:2]), ("Size", ["S", "M", "L"])]
    if category_slug == "beauty":
        option_name = "Shade" if "Lip" in noun else "Scent"
        values = (
            ["Natural", "Rose", "Citrus"]
            if option_name == "Scent"
            else ["Nude", "Rose", "Berry"]
        )
        return [(option_name, values), ("Size", ["30ml", "60ml"])]
    if category_slug == "toys":
        return [("Color", colors[:3]), ("Edition", ["Standard", "Deluxe"])]
    return [
        ("Flavor", ["Original", "Sweet", "Spicy"]),
        ("Pack Size", ["Single", "Family Pack"]),
    ]


def _modifier_for(attributes: dict[str, str]) -> Decimal:
    modifiers = {
        "M": Decimal("1.50"),
        "L": Decimal("3.00"),
        "XL": Decimal("4.50"),
        "Medium": Decimal("4.00"),
        "Large": Decimal("8.00"),
        "Pro": Decimal("18.00"),
        "128GB": Decimal("0.00"),
        "256GB": Decimal("22.00"),
        "512GB": Decimal("48.00"),
        "Hardcover": Decimal("5.00"),
        "Khmer": Decimal("1.00"),
        "60ml": Decimal("6.00"),
        "Deluxe": Decimal("9.00"),
        "Family Pack": Decimal("5.50"),
    }
    return round_money(
        sum(
            (modifiers.get(value, Decimal("0.00")) for value in attributes.values()),
            Decimal("0.00"),
        )
    )


def _build_variants(
    product_sku: str, category_slug: str, noun: str, key: str
) -> tuple[VariantSeed, ...]:
    axes = _variant_axes(category_slug, noun, key)
    rng = seeded_rng(f"variants:{key}")
    variants: list[VariantSeed] = []
    for number, values in enumerate(
        itertools.product(*(values for _, values in axes)), start=1
    ):
        attributes = {
            axis_name: value for (axis_name, _), value in zip(axes, values, strict=True)
        }
        name = " / ".join(values)
        sku_suffix = "-".join(_code(value) for value in values)
        variants.append(
            VariantSeed(
                name=name,
                sku=f"{product_sku}-{sku_suffix}",
                attributes=attributes,
                price_modifier=_modifier_for(attributes),
                quantity=rng.randint(16, 95),
                warehouse_location=f"{category_slug[:2].upper()}-{(number - 1) // 10 + 1:02d}-{number:02d}",
            )
        )
    return tuple(variants)


def _product_attributes(
    category_slug: str, brand: str, axes: list[tuple[str, list[str]]], rng
) -> dict:
    shared: dict[str, object] = {
        "Brand": brand,
        "Origin": "PhsarKhmer Demo Catalog",
        "Warranty": "7-day marketplace return support",
        "Variant Options": {name: values for name, values in axes},
    }
    if category_slug == "electronics":
        shared.update(
            {
                "Connectivity": rng.choice(["Bluetooth 5.3", "USB-C", "Wi-Fi 6"]),
                "Warranty": "1 Year",
            }
        )
    elif category_slug == "clothing":
        shared.update(
            {
                "Material": rng.choice(["100% Cotton", "Cotton Blend", "Linen Blend"]),
                "Care": "Machine wash cold",
            }
        )
    elif category_slug == "books":
        shared.update(
            {
                "Genre": rng.choice(
                    ["Business", "Technology", "Fiction", "Personal Development"]
                ),
                "Pages": rng.randint(180, 480),
            }
        )
    elif category_slug == "home-garden":
        shared.update(
            {
                "Material": rng.choice(["Bamboo", "Ceramic", "Cotton", "Solid Wood"]),
                "Care": "Wipe clean",
            }
        )
    elif category_slug == "sports":
        shared.update(
            {
                "Best For": rng.choice(["Training", "Outdoor", "Home Gym"]),
                "Material": rng.choice(["Polyester", "Rubber", "Aluminum"]),
            }
        )
    elif category_slug == "beauty":
        shared.update(
            {
                "Suitable For": rng.choice(
                    ["All Skin Types", "Dry Skin", "Sensitive Skin"]
                ),
                "Cruelty Free": True,
            }
        )
    elif category_slug == "toys":
        shared.update(
            {"Age Range": rng.choice(["3+", "5+", "8+"]), "Safety Tested": True}
        )
    else:
        shared.update({"Storage": "Store in a cool, dry place", "Country": "Cambodia"})
    return shared


def _build_product_seeds(
    vendors: list[SeededVendor],
    category_map: dict[str, Category],
    products_per_vendor: int,
) -> list[ProductSeed]:
    seeds: list[ProductSeed] = []
    category_offsets: dict[str, int] = {}
    for vendor_position, vendor in enumerate(vendors, start=1):
        theme = CATEGORY_THEMES[vendor.specialty_slug]
        category = category_map[vendor.specialty_slug]
        offset = category_offsets.get(vendor.specialty_slug, 0)
        category_offsets[vendor.specialty_slug] = offset + products_per_vendor

        for local_index in range(products_per_vendor):
            noun_index = (offset + local_index) % len(theme["nouns"])
            noun = theme["nouns"][noun_index]
            rng = seeded_rng(f"product:{vendor.user.username}:{local_index}")
            brand = theme["brands"][rng.randrange(len(theme["brands"]))]
            name = noun if vendor.specialty_slug == "books" else f"{brand} {noun}"
            sku = f"PK-{vendor_position:02d}-{theme['code']}-{local_index + 1:02d}"
            slug = slugify(f"{vendor.user.username}-{name}")
            base_price = random_price(rng, *theme["price"])
            axes = _variant_axes(
                vendor.specialty_slug, noun, f"{vendor.user.username}:{local_index}"
            )
            variants = _build_variants(
                sku,
                vendor.specialty_slug,
                noun,
                f"{vendor.user.username}:{local_index}",
            )
            attributes = _product_attributes(vendor.specialty_slug, brand, axes, rng)
            short = (
                f"{name} with selectable {', '.join(axis[0] for axis in axes)} options."
            )
            description = (
                f"{name} is part of {vendor.user.full_name}'s curated {category.name} collection. "
                f"Choose the exact {', '.join(axis[0].lower() for axis in axes)} combination before adding it to your cart. "
                "Every option has its own SKU, price adjustment and inventory quantity, demonstrating PhsarKhmer's complete product-variant workflow."
            )
            seeds.append(
                ProductSeed(
                    vendor=vendor,
                    category=category,
                    index=local_index + 1,
                    name=name,
                    slug=slug,
                    sku=sku,
                    description=description,
                    short_description=short,
                    base_price=base_price,
                    sale_price=maybe_sale_price(rng, base_price),
                    weight_kg=round_money(Decimal(str(rng.uniform(0.15, 4.8)))),
                    attributes=attributes,
                    is_featured=(local_index in {0, 4}) or rng.random() < 0.12,
                    view_count=rng.randint(40, 2400),
                    image_query=f"{noun} product photography",
                    variants=variants,
                )
            )
    return seeds


async def _load_category_map(session: AsyncSession) -> dict[str, Category]:
    result = await session.execute(select(Category))
    categories = {category.slug: category for category in result.scalars().all()}
    missing = set(CATEGORY_THEMES) - set(categories)
    if missing:
        raise RuntimeError(
            f"Missing categories: {', '.join(sorted(missing))}. Run seed_categories.py first."
        )
    return categories


async def seed_products(
    session: AsyncSession,
    vendors: list[SeededVendor],
    category_map: dict[str, Category] | None = None,
    products_per_vendor: int = PRODUCTS_PER_VENDOR,
) -> list[Product]:
    if products_per_vendor != PRODUCTS_PER_VENDOR:
        raise ValueError(
            f"The curated demo catalog defines {PRODUCTS_PER_VENDOR} products per vendor."
        )
    if category_map is None:
        category_map = await _load_category_map(session)

    step(
        f"📦 Upserting {products_per_vendor} variant-rich products for each of {len(vendors)} stores…"
    )
    seeds = _build_product_seeds(vendors, category_map, products_per_vendor)

    image_urls = await ensure_assets(
        [
            AssetRequest(
                kind="product",
                key=seed.slug,
                title=seed.name,
                subtitle=seed.vendor.user.full_name,
                query=seed.image_query,
                category_slug=seed.vendor.specialty_slug,
            )
            for seed in seeds
        ]
    )

    result = await session.execute(
        select(Product)
        .where(Product.sku.in_([seed.sku for seed in seeds]))
        .options(
            selectinload(Product.images),
            selectinload(Product.variants).selectinload(ProductVariant.inventory),
        )
    )
    existing_products = {
        product.sku: product for product in result.scalars().unique().all()
    }

    products: list[Product] = []
    created_products = 0
    created_variants = 0
    for seed in seeds:
        product = existing_products.get(seed.sku)
        if product is None:
            # Explicitly initialise relationship collections before the first
            # flush. Once a new object becomes persistent, reading an
            # uninitialised relationship can trigger an async lazy-load and
            # raise MissingGreenlet.
            product = Product(
                sku=seed.sku,
                vendor_id=seed.vendor.user.id,
                category_id=seed.category.id,
                name=seed.name,
                slug=seed.slug,
                base_price=seed.base_price,
                images=[],
                variants=[],
            )
            session.add(product)
            existing_products[seed.sku] = product
            created_products += 1

        product.vendor_id = seed.vendor.user.id
        product.category_id = seed.category.id
        product.name = seed.name
        product.slug = seed.slug
        product.description = seed.description
        product.short_description = seed.short_description
        product.base_price = seed.base_price
        product.sale_price = seed.sale_price
        product.weight_kg = seed.weight_kg
        product.is_active = True
        product.is_featured = seed.is_featured
        product.meta_title = f"{seed.name} | {seed.vendor.user.full_name}"
        product.meta_description = seed.short_description
        product.attributes = seed.attributes
        product.view_count = seed.view_count
        product.average_rating = Decimal("0.00")
        product.review_count = 0

        # Existing products were eager-loaded above, while new products have
        # an explicitly initialised collection. Replacing the loaded collection
        # lets delete-orphan remove old rows without any implicit database I/O.
        product.images.clear()
        product.images.append(
            ProductImage(
                url=image_urls[seed.slug],
                alt_text=f"{seed.name} sold by {seed.vendor.user.full_name}",
                is_primary=True,
                sort_order=0,
            )
        )

        variants_by_sku = {variant.sku: variant for variant in product.variants}
        desired_skus = {variant_seed.sku for variant_seed in seed.variants}
        for stale_variant in product.variants:
            if stale_variant.sku not in desired_skus:
                stale_variant.is_active = False

        for variant_seed in seed.variants:
            variant = variants_by_sku.get(variant_seed.sku)
            if variant is None:
                # Create the one-to-one inventory object before flushing the new
                # variant. Reading variant.inventory after a flush would otherwise
                # attempt another async lazy-load.
                inventory = Inventory(
                    quantity_on_hand=variant_seed.quantity,
                    quantity_reserved=0,
                )
                variant = ProductVariant(
                    product=product,
                    sku=variant_seed.sku,
                    name=variant_seed.name,
                    inventory=inventory,
                )
                session.add(variant)
                created_variants += 1
                is_new_inventory = True
            else:
                # Existing variants and their inventory were eager-loaded by the
                # initial query, so this access never performs implicit I/O.
                inventory = variant.inventory
                is_new_inventory = inventory is None
                if inventory is None:
                    inventory = Inventory(
                        variant=variant,
                        quantity_on_hand=variant_seed.quantity,
                        quantity_reserved=0,
                    )
                    session.add(inventory)

            variant.name = variant_seed.name
            variant.price_modifier = variant_seed.price_modifier
            variant.attributes = variant_seed.attributes
            variant.is_active = True

            if is_new_inventory:
                inventory.quantity_on_hand = variant_seed.quantity
                inventory.quantity_reserved = 0
            else:
                inventory.quantity_on_hand = max(
                    variant_seed.quantity,
                    inventory.quantity_reserved,
                )
            inventory.reorder_point = max(5, variant_seed.quantity // 5)
            inventory.reorder_quantity = max(12, variant_seed.quantity // 2)
            inventory.warehouse_location = variant_seed.warehouse_location
            await session.flush()

            if is_new_inventory:
                session.add(
                    InventoryTransaction(
                        inventory_id=inventory.id,
                        quantity=variant_seed.quantity,
                        transaction_type=InventoryTransactionType.INITIAL_STOCK,
                        reference=f"SEED-{variant_seed.sku}",
                        notes="Initial stock created by the deterministic PhsarKhmer demo seed.",
                        performed_by=seed.vendor.user.id,
                    )
                )

        products.append(product)

    await session.flush()
    success(
        f"Catalog ready ({created_products} products and {created_variants} variants created; "
        f"{len(products)} products total in this demo set)."
    )
    return products


async def _run_standalone() -> None:
    from app.models.auth.user import User
    from app.models.enums.user import UserRole
    from seed_vendors_data import VENDOR_SPECS

    engine, factory = build_engine_and_factory()
    async with factory() as session:
        result = await session.execute(
            select(User).where(
                User.role == UserRole.VENDOR,
                User.username.in_([spec["username"] for spec in VENDOR_SPECS]),
            )
        )
        by_username = {user.username: user for user in result.scalars().all()}
        vendors = [
            SeededVendor(
                user=by_username[spec["username"]],
                specialty_slug=spec["specialty_slug"],
            )
            for spec in VENDOR_SPECS
            if spec["username"] in by_username
        ]
        if len(vendors) != len(VENDOR_SPECS):
            raise RuntimeError(
                "Demo vendors are missing. Run seed_vendors_data.py first."
            )
        await seed_products(session, vendors)
        await session.commit()
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(_run_standalone())
