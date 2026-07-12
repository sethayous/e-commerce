#!/usr/bin/env python3
"""
Seeds 100 products: the 10 templates below, listed once per vendor
(10 vendors x 10 templates = 100 products), each with a unique SKU/slug.

Depends on vendors and categories already existing in the database.

Standalone:  python scripts/seed_products_data.py
             (loads existing vendors/categories from the DB - run
             seed_vendors_data.py and seed_categories.py first, or just
             run seed_all.py, which handles the ordering for you)
As a module: from seed_products_data import seed_products, PRODUCT_TEMPLATES
"""

from __future__ import annotations

import asyncio
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from utils import CATEGORY_IMAGES, get_engine_and_factory, print_step, slugify

from app.models.auth.user import User
from app.models.catalog.category import Category
from app.models.catalog.product import Product
from app.models.catalog.product_image import ProductImage
from app.models.enums.user import UserRole
from app.models.inventory.inventory import Inventory

PRODUCT_TEMPLATES = [
    {
        "name": "MacBook Pro 14-inch M4",
        "sku": "APPLE-MBP-M4-14",
        "base_price": Decimal("1999.00"),
        "short_description": "Apple's most powerful laptop with M4 chip and 18-hour battery life.",
        "description": "The MacBook Pro 14-inch features the revolutionary Apple M4 chip, delivering extraordinary performance for professionals. With a stunning Liquid Retina XDR display, all-day battery life, and advanced connectivity, it's the ultimate tool for creative work.",
        "category_slug": "electronics",
        "is_featured": True,
        "stock": 45,
        "attributes": {
            "Brand": "Apple",
            "RAM": "16GB",
            "Storage": "512GB SSD",
            "Display": "14.2-inch",
        },
    },
    {
        "name": "Sony WH-1000XM5 Headphones",
        "sku": "SONY-WH1000XM5",
        "base_price": Decimal("399.00"),
        "sale_price": Decimal("279.00"),
        "short_description": "Industry-leading noise cancellation with 30-hour battery.",
        "description": "Experience music the way it was meant to be heard. The WH-1000XM5 features eight microphones for precise voice capture and exceptional call quality.",
        "category_slug": "electronics",
        "is_featured": True,
        "stock": 120,
        "attributes": {
            "Brand": "Sony",
            "Type": "Over-ear",
            "Battery": "30 hours",
            "Connectivity": "Bluetooth 5.2",
        },
    },
    {
        "name": "Premium Cotton T-Shirt",
        "sku": "APPAREL-TSHIRT-001",
        "base_price": Decimal("29.99"),
        "short_description": "Ultra-soft 100% organic cotton tee, available in 12 colours.",
        "description": "Made from sustainably sourced organic cotton, this everyday essential is as comfortable as it is stylish. Pre-shrunk fabric ensures a consistent fit wash after wash.",
        "category_slug": "clothing",
        "is_featured": False,
        "stock": 500,
        "attributes": {
            "Material": "100% Organic Cotton",
            "Fit": "Regular",
            "Care": "Machine wash cold",
        },
    },
    {
        "name": "Levi's 501 Original Jeans",
        "sku": "LEVIS-501-32-32",
        "base_price": Decimal("89.50"),
        "sale_price": Decimal("64.99"),
        "short_description": "The original 5-pocket button fly jean since 1873.",
        "description": "Levi's 501 Original Jeans are the archetype of American style. Made with durable denim and the signature button fly, these jeans only get better with time.",
        "category_slug": "clothing",
        "is_featured": True,
        "stock": 200,
        "attributes": {
            "Brand": "Levi's",
            "Fit": "Original",
            "Rise": "Mid Rise",
            "Closure": "Button Fly",
        },
    },
    {
        "name": "Atomic Habits",
        "sku": "BOOK-ATOMIC-HABITS",
        "base_price": Decimal("18.99"),
        "short_description": "Tiny changes, remarkable results by James Clear.",
        "description": "No matter your goals, Atomic Habits offers a proven framework for improving — every day. James Clear reveals practical strategies that will teach you exactly how to form good habits, break bad ones, and master the tiny behaviours that lead to remarkable results.",
        "category_slug": "books",
        "is_featured": False,
        "stock": 300,
        "attributes": {
            "Author": "James Clear",
            "Pages": "320",
            "Publisher": "Avery",
            "Format": "Paperback",
        },
    },
    {
        "name": 'VIZIO 65" 4K Smart TV',
        "sku": "VIZIO-65-4K-V75",
        "base_price": Decimal("649.00"),
        "sale_price": Decimal("499.00"),
        "short_description": "65-inch 4K UHD with Dolby Vision and SmartCast built-in.",
        "description": "Enjoy brilliant 4K picture quality with support for HDR10+, Dolby Vision, and HLG. The built-in SmartCast platform gives you access to thousands of streaming channels.",
        "category_slug": "electronics",
        "is_featured": True,
        "stock": 30,
        "attributes": {
            "Screen Size": "65 inches",
            "Resolution": "4K UHD",
            "HDR": "Dolby Vision, HDR10+",
            "Smart Platform": "SmartCast",
        },
    },
    {
        "name": "Yoga Mat Pro 6mm",
        "sku": "SPORT-YOGAMAT-6MM",
        "base_price": Decimal("49.99"),
        "short_description": "Non-slip TPE yoga mat with alignment lines and carry strap.",
        "description": "Designed for serious practitioners, this 6mm thick yoga mat provides superior cushioning and grip. The eco-friendly TPE material is odourless and easy to clean.",
        "category_slug": "sports",
        "is_featured": False,
        "stock": 150,
        "attributes": {
            "Material": "TPE",
            "Thickness": "6mm",
            "Dimensions": "183 x 61 cm",
            "Weight": "1.2 kg",
        },
    },
    {
        "name": "Instant Pot Duo 7-in-1",
        "sku": "KITCHEN-INSTAPOT-DUO",
        "base_price": Decimal("99.95"),
        "sale_price": Decimal("79.99"),
        "short_description": "Pressure cooker, slow cooker, rice cooker, steamer, sauté, yogurt maker & warmer.",
        "description": "The Instant Pot Duo is the kitchen appliance that does it all. Replace 7 kitchen appliances with one multi-cooker, saving counter space and simplifying meal prep.",
        "category_slug": "home-garden",
        "is_featured": True,
        "stock": 85,
        "attributes": {
            "Capacity": "6 Quart",
            "Functions": "7-in-1",
            "Presets": "14",
            "Power": "1000W",
        },
    },
    {
        "name": "LEGO Technic Bugatti Bolide",
        "sku": "LEGO-TECHNIC-42151",
        "base_price": Decimal("199.99"),
        "short_description": "905-piece Bugatti hypercar model for ages 18+.",
        "description": "Capture the essence of Bugatti's track-only hypercar with this detailed LEGO Technic model. Features an opening engine hood, articulated steering, and a detailed W16 engine.",
        "category_slug": "toys",
        "is_featured": False,
        "stock": 60,
        "attributes": {
            "Pieces": "905",
            "Age": "18+",
            "Dimensions": "11x28x15 cm",
            "Theme": "Technic",
        },
    },
    {
        "name": "The Ordinary Niacinamide 10% + Zinc 1%",
        "sku": "BEAUTY-ORDINARY-NIA10",
        "base_price": Decimal("7.99"),
        "short_description": "High-strength vitamin and mineral blemish formula.",
        "description": "A high-strength vitamin and mineral blemish formula that visibly reduces the appearance of skin blemishes and congestion. A water-based formula that reduces the appearance of enlarged pores.",
        "category_slug": "beauty",
        "is_featured": False,
        "stock": 400,
        "attributes": {
            "Brand": "The Ordinary",
            "Size": "30ml",
            "Skin Type": "All",
            "Key Ingredient": "Niacinamide 10%",
        },
    },
]


async def seed_products(
    session: AsyncSession,
    vendors: list[User],
    category_map: dict[str, Category],
) -> list[Product]:
    """
    Create PRODUCT_TEMPLATES once per vendor: len(vendors) x len(PRODUCT_TEMPLATES)
    products in total (10 vendors x 10 templates = 100 by default).

    Every vendor lists the same 10 items - like several sellers on a real
    marketplace carrying an overlapping catalogue - so each copy gets a
    vendor-suffixed slug/SKU to satisfy uniqueness constraints, while name,
    price, description and stock stay identical to the template.
    """
    print_step("📦 Creating products…")

    products: list[Product] = []
    for vendor_index, vendor in enumerate(vendors, start=1):
        for pdata in PRODUCT_TEMPLATES:
            cat = category_map[pdata["category_slug"]]
            slug = f"{slugify(pdata['name'])}-v{vendor_index}"
            sku = f"{pdata['sku']}-V{vendor_index:02d}"

            product = Product(
                vendor_id=vendor.id,
                category_id=cat.id,
                name=pdata["name"],
                slug=slug,
                sku=sku,
                base_price=pdata["base_price"],
                sale_price=pdata.get("sale_price"),
                short_description=pdata.get("short_description"),
                description=pdata.get("description"),
                is_active=True,
                is_featured=pdata.get("is_featured", False),
                attributes=pdata.get("attributes"),
                average_rating=Decimal("4.2"),
                review_count=37,
            )
            session.add(product)
            await session.flush()  # need product.id for the FKs below

            image = ProductImage(
                product_id=product.id,
                url=CATEGORY_IMAGES.get(pdata["category_slug"], ""),
                alt_text=pdata["name"],
                is_primary=True,
                sort_order=0,
            )
            session.add(image)

            inventory = Inventory(
                product_id=product.id,
                quantity_available=pdata["stock"],
                reorder_point=10,
                reorder_quantity=50,
            )
            session.add(inventory)

            products.append(product)

    await session.flush()
    return products


async def _load_existing_vendors(session: AsyncSession) -> list[User]:
    """Standalone-run only: pulls whatever vendors already exist instead of
    creating new ones (seed_products_data.py never creates users itself)."""
    result = await session.execute(select(User).where(User.role == UserRole.VENDOR))
    return list(result.scalars().all())


async def _load_existing_categories(session: AsyncSession) -> dict[str, Category]:
    """Standalone-run only: pulls whatever categories already exist."""
    result = await session.execute(select(Category))
    return {c.slug: c for c in result.scalars().all()}


async def main() -> None:
    engine, factory = get_engine_and_factory()
    async with factory() as session:
        vendors = await _load_existing_vendors(session)
        category_map = await _load_existing_categories(session)

        if not vendors or not category_map:
            print("❌ No vendors and/or categories found in the database.")
            print("   Run seed_vendors_data.py and seed_categories.py first")
            print("   (or just run seed_all.py, which handles the ordering).")
            await engine.dispose()
            return

        products = await seed_products(session, vendors, category_map)
        await session.commit()
    await engine.dispose()
    print(f"✅ {len(products)} products seeded across {len(vendors)} vendors.")


if __name__ == "__main__":
    asyncio.run(main())
