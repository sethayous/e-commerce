#!/usr/bin/env python3
"""
Development seed data script.

Creates realistic sample data for local development and testing.
Run AFTER running Alembic migrations:

    docker compose exec api python scripts/seed_data.py

Or directly:
    python scripts/seed_data.py

WARNING: This script deletes existing data before seeding.
         Never run in production.
"""

from __future__ import annotations

import asyncio
import os
import sys
from decimal import Decimal

# Allow importing app modules from repo root
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config.settings import settings
from app.core.security.tokens import hash_password
from app.models.auth.user import User
from app.models.catalog.category import Category
from app.models.catalog.product import Product
from app.models.catalog.product_image import ProductImage
from app.models.enums.user import UserRole
from app.models.inventory.inventory import Inventory
from app.models.marketing.coupon import Coupon

# ── Sample data ───────────────────────────────────────────────────────────────

ADMIN_USER = {
    "email": "admin@example.com",
    "username": "admin",
    "password": "AdminPass1",
    "full_name": "Platform Admin",
    "role": UserRole.ADMIN,
}

VENDOR_USER = {
    "email": "vendor@example.com",
    "username": "acme_vendor",
    "password": "VendorPass1",
    "full_name": "ACME Store",
    "role": UserRole.VENDOR,
}

CUSTOMER_USER = {
    "email": "customer@example.com",
    "username": "john_doe",
    "password": "CustomerPass1",
    "full_name": "John Doe",
    "role": UserRole.CUSTOMER,
}

CATEGORIES = [
    {
        "name": "Electronics",
        "slug": "electronics",
        "emoji": "💻",
    },
    {
        "name": "Clothing",
        "slug": "clothing",
        "emoji": "👕",
    },
    {
        "name": "Books",
        "slug": "books",
        "emoji": "📚",
    },
    {
        "name": "Home & Garden",
        "slug": "home-garden",
        "emoji": "🏠",
    },
    {
        "name": "Sports",
        "slug": "sports",
        "emoji": "⚽",
    },
    {
        "name": "Beauty",
        "slug": "beauty",
        "emoji": "💄",
    },
    {
        "name": "Toys",
        "slug": "toys",
        "emoji": "🧸",
    },
    {
        "name": "Food & Grocery",
        "slug": "food-grocery",
        "emoji": "🍎",
    },
]

PRODUCTS = [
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

COUPONS = [
    {
        "code": "WELCOME10",
        "description": "10% off first order",
        "discount_type": "percentage",
        "discount_value": Decimal("10.00"),
        "minimum_order_amount": Decimal("25.00"),
        "max_uses": 1000,
    },
    {
        "code": "SAVE20",
        "description": "$20 off orders over $100",
        "discount_type": "fixed",
        "discount_value": Decimal("20.00"),
        "minimum_order_amount": Decimal("100.00"),
        "max_uses": 500,
    },
    {
        "code": "FLASH50",
        "description": "50% flash sale",
        "discount_type": "percentage",
        "discount_value": Decimal("50.00"),
        "minimum_order_amount": Decimal("0.00"),
        "max_uses": 100,
    },
]

# Placeholder Unsplash images per category
CATEGORY_IMAGES = {
    "electronics": "https://images.unsplash.com/photo-1498049794561-7780e7231661?w=800",
    "clothing": "https://images.unsplash.com/photo-1556905055-8f358a7a47b2?w=800",
    "books": "https://images.unsplash.com/photo-1512820790803-83ca734da794?w=800",
    "home-garden": "https://images.unsplash.com/photo-1484101403633-562f891dc89a?w=800",
    "sports": "https://images.unsplash.com/photo-1461896836934-ffe607ba8211?w=800",
    "beauty": "https://images.unsplash.com/photo-1596462502278-27bfdc403348?w=800",
    "toys": "https://images.unsplash.com/photo-1558618666-fcd25c85cd64?w=800",
    "food-grocery": "https://images.unsplash.com/photo-1518843875459-f738682238a6?w=800",
}


# ── Seeder ────────────────────────────────────────────────────────────────────


async def seed():
    print("🌱 Starting database seed…")

    engine = create_async_engine(settings.ASYNC_DATABASE_URL, echo=False)
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async with factory() as session:
        # ── Users ──────────────────────────────────────────────────────────────
        print("  👤 Creating users…")
        users: dict[str, User] = {}

        for udata in [ADMIN_USER, VENDOR_USER, CUSTOMER_USER]:
            user = User(
                email=udata["email"],
                username=udata["username"],
                hashed_password=hash_password(udata["password"]),
                full_name=udata["full_name"],
                role=udata["role"],
                is_active=True,
                is_email_verified=True,
            )
            session.add(user)
            users[udata["role"].value] = user

        await session.flush()
        vendor = users[UserRole.VENDOR.value]

        # ── Categories ─────────────────────────────────────────────────────────
        print("  📂 Creating categories…")
        category_map: dict[str, Category] = {}

        for cdata in CATEGORIES:
            cat = Category(
                name=cdata["name"],
                slug=cdata["slug"],
                is_active=True,
                sort_order=CATEGORIES.index(cdata),
                image_url=CATEGORY_IMAGES.get(cdata["slug"]),
            )
            session.add(cat)
            category_map[cdata["slug"]] = cat

        await session.flush()

        # ── Products ───────────────────────────────────────────────────────────
        print("  📦 Creating products…")
        for pdata in PRODUCTS:
            cat = category_map[pdata["category_slug"]]
            slug = (
                pdata["name"]
                .lower()
                .replace(" ", "-")
                .replace('"', "")
                .replace("'", "")
            )

            product = Product(
                vendor_id=vendor.id,
                category_id=cat.id,
                name=pdata["name"],
                slug=slug,
                sku=pdata["sku"],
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
            await session.flush()

            # Primary image
            image = ProductImage(
                product_id=product.id,
                url=CATEGORY_IMAGES.get(pdata["category_slug"], ""),
                alt_text=pdata["name"],
                is_primary=True,
                sort_order=0,
            )
            session.add(image)

            # Inventory
            inventory = Inventory(
                product_id=product.id,
                quantity_available=pdata["stock"],
                reorder_point=10,
                reorder_quantity=50,
            )
            session.add(inventory)

        await session.flush()

        # ── Coupons ────────────────────────────────────────────────────────────
        print("  🎟️  Creating coupons…")
        for cdata in COUPONS:
            coupon = Coupon(**cdata)
            session.add(coupon)

        await session.commit()

    await engine.dispose()

    print("\n✅ Seed complete!")
    print(f"\n  Admin:    {ADMIN_USER['email']} / {ADMIN_USER['password']}")
    print(f"  Vendor:   {VENDOR_USER['email']} / {VENDOR_USER['password']}")
    print(f"  Customer: {CUSTOMER_USER['email']} / {CUSTOMER_USER['password']}")
    print("\n  API docs: http://localhost:8000/docs")


if __name__ == "__main__":
    asyncio.run(seed())
