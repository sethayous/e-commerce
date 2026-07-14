#!/usr/bin/env python3
"""
Seeds new products for a set of vendors — the additive, "10 per vendor"
part of the brief.

Each vendor (see seed_vendors_data.SeededVendor) has a specialty category.
For that category we build product names by combining a brand + adjective +
"noun" (base product type), e.g. "Nova Pro Wireless Earbuds", drawn from
category-specific word pools below. This keeps every run's output feeling
hand-written instead of templated, while scaling to however many products a
user wants to generate — including *many* re-runs — without the pools ever
running dry.

Two layers keep products "a little different" and, where possible, genuinely
new (per the brief):

  1. Within a single run, `used_nouns` tracks which base product types have
     already been picked for each category, so two vendors sharing a
     category don't both get e.g. "Wireless Earbuds" — each gets a
     different base item where the pool allows it.
  2. Every product's slug/SKU is guaranteed unique against the whole
     database (see utils.unique_slug / unique_sku), so even once a
     category's noun pool is exhausted (after enough re-runs) and nouns
     start repeating, a fresh brand + adjective pairing still means no two
     products are ever literally identical.

Books don't fit the brand/adjective/noun shape (nobody buys a "Nova Pro
Book"), so they get their own generator using title/author/genre instead.
"""

from __future__ import annotations

# --- Make the repo root importable (so `app.*` imports below resolve) -----
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import asyncio
import random
import re
from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth.user import User
from app.models.catalog.category import Category
from app.models.catalog.product import Product
from app.models.catalog.product_image import ProductImage
from app.models.catalog.product_variant import ProductVariant
from app.models.enums.inventory import InventoryTransactionType
from app.models.enums.user import UserRole
from app.models.inventory.inventory import Inventory
from app.models.inventory.inventory_transaction import InventoryTransaction
from seed_categories import CATEGORIES, CATEGORY_IMAGES
from utils import (
    SeededVendor,
    build_engine_and_factory,
    get_existing_product_skus,
    get_existing_product_slugs,
    maybe_sale_price,
    random_person_name,
    random_price,
    random_rating,
    slugify,
    step,
    success,
    unique_sku,
    unique_slug,
)

# ── Product word pools, one entry per non-book category ─────────────────────
#
# Product name = "{brand} {adjective} {noun}", e.g. "Northfield Heritage
# Denim Jacket". 10 brands x 10 adjectives x 15 nouns = 1,500 combinations
# per category before anything repeats verbatim.
CATEGORY_THEMES: dict[str, dict] = {
    "electronics": {
        "code": "ELEC",
        "price_range": (19.99, 349.99),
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
            "Fitness Tracker Band",
            "Portable SSD Drive",
            "Mini Projector",
        ],
        "brands": [
            "Nova",
            "Pulse",
            "Vertex",
            "Orbit",
            "Zenith",
            "Quantum",
            "Apex",
            "Fusion",
            "Nimbus",
            "Volt",
        ],
        "adjectives": [
            "Pro",
            "Elite",
            "Ultra",
            "Max",
            "Air",
            "X-Series",
            "2.0",
            "Lite",
            "Plus",
            "Studio",
        ],
    },
    "clothing": {
        "code": "CLTH",
        "price_range": (14.99, 149.99),
        "nouns": [
            "Denim Jacket",
            "Wool Sweater",
            "Running Shorts",
            "Flannel Shirt",
            "Linen Trousers",
            "Puffer Vest",
            "Graphic Hoodie",
            "Chino Pants",
            "Silk Scarf",
            "Leather Belt",
            "Cargo Pants",
            "Knit Beanie",
            "Athletic Joggers",
            "Trench Coat",
            "Polo Shirt",
        ],
        "brands": [
            "Northfield",
            "Harbor & Co",
            "Wildwood",
            "Meridian",
            "Birchline",
            "Coastal",
            "Ironwood",
            "Alderbrook",
            "Sablewood",
            "Elmstead",
        ],
        "adjectives": [
            "Classic",
            "Heritage",
            "Modern Fit",
            "Relaxed",
            "Tailored",
            "Everyday",
            "Signature",
            "Original",
            "Essential",
            "Premium",
        ],
    },
    "home-garden": {
        "code": "HOME",
        "price_range": (14.99, 179.99),
        "nouns": [
            "Cast Iron Skillet",
            "Ceramic Planter Set",
            "Memory Foam Pillow",
            "Standing Desk Lamp",
            "Bamboo Cutting Board",
            "Weighted Blanket",
            "Air Purifier",
            "Garden Tool Set",
            "Storage Ottoman",
            "Wall Clock",
            "Throw Blanket",
            "Scented Candle Set",
            "Kitchen Knife Set",
            "Indoor Herb Garden Kit",
            "Area Rug",
        ],
        "brands": [
            "Hearthstone",
            "Willow & Oak",
            "Cedar Grove",
            "Northlane",
            "Amberly",
            "Foxglove",
            "Homestead",
            "Rivermill",
            "Clearwater",
            "Thistle & Co",
        ],
        "adjectives": [
            "Deluxe",
            "Rustic",
            "Modern",
            "Compact",
            "Farmhouse",
            "Minimalist",
            "Cozy",
            "Sturdy",
            "Classic",
            "Artisan",
        ],
    },
    "sports": {
        "code": "SPRT",
        "price_range": (11.99, 219.99),
        "nouns": [
            "Resistance Bands Set",
            "Adjustable Dumbbell",
            "Trail Running Shoes",
            "Camping Tent",
            "Insulated Water Bottle",
            "Cycling Helmet",
            "Foam Roller",
            "Hiking Backpack",
            "Jump Rope",
            "Yoga Block Set",
            "Fishing Rod",
            "Basketball",
            "Tennis Racket",
            "Sleeping Bag",
            "Balance Board",
        ],
        "brands": [
            "Summit",
            "Ridgeline",
            "Trailhead",
            "Ironclad",
            "Peak Performance",
            "Outland",
            "Stride",
            "Basecamp",
            "Endure",
            "Momentum",
        ],
        "adjectives": [
            "Pro",
            "All-Terrain",
            "Lightweight",
            "Advanced",
            "Elite",
            "Trail",
            "Performance",
            "Endurance",
            "Compact",
            "All-Weather",
        ],
    },
    "beauty": {
        "code": "BEAU",
        "price_range": (5.99, 44.99),
        "nouns": [
            "Vitamin C Serum",
            "Hydrating Face Cream",
            "Matte Lipstick",
            "Clay Face Mask",
            "Setting Powder",
            "Body Lotion",
            "Hair Repair Oil",
            "Eyeshadow Palette",
            "Sunscreen SPF50",
            "Micellar Water",
            "Retinol Night Cream",
            "Lip Balm Trio",
            "Exfoliating Scrub",
            "Brow Gel",
            "Facial Cleanser",
        ],
        "brands": [
            "Lumine",
            "Verde Botanicals",
            "Petal & Stone",
            "Glow Lab",
            "Bloomwell",
            "Sable Beauty",
            "Aurelia",
            "Marbleglow",
            "Bare Bloom",
            "Silkroot",
        ],
        "adjectives": [
            "Radiant",
            "Nourishing",
            "Botanical",
            "Everyday",
            "Advanced",
            "Gentle",
            "Brightening",
            "Restorative",
            "Pure",
            "Velvet",
        ],
    },
    "toys": {
        "code": "TOYS",
        "price_range": (9.99, 119.99),
        "nouns": [
            "Building Block Set",
            "Remote Control Car",
            "Plush Animal",
            "1000-Piece Puzzle",
            "Family Board Game",
            "Art & Craft Kit",
            "Play Kitchen Set",
            "Action Figure",
            "Toy Castle Playset",
            "Wooden Train Set",
            "STEM Robotics Kit",
            "Card Game",
            "Pop-Up Play Tent",
            "Ride-On Toy",
            "Musical Instrument Toy",
        ],
        "brands": [
            "Playnest",
            "Tinker Town",
            "Wonderblock",
            "Little Explorers",
            "BrightBrick",
            "Funcraft",
            "Kidoo",
            "Sprocket & Sprout",
            "Toyworks",
            "Buildify",
        ],
        "adjectives": [
            "Deluxe",
            "Classic",
            "Mega",
            "Junior",
            "Interactive",
            "Educational",
            "Colorful",
            "Adventure",
            "Creative",
            "Starter",
        ],
    },
    "food-grocery": {
        "code": "FOOD",
        "price_range": (3.99, 34.99),
        "nouns": [
            "Organic Coffee Beans",
            "Extra Virgin Olive Oil",
            "Raw Honey Jar",
            "Herbal Tea Sampler",
            "Dark Chocolate Bar Set",
            "Trail Mix Pack",
            "Cold-Pressed Juice Set",
            "Protein Bar Box",
            "Spice Blend Set",
            "Granola Pack",
            "Nut Butter Trio",
            "Pasta Sauce Jar",
            "Sparkling Water Pack",
            "Dried Fruit Mix",
            "Artisan Bread Mix",
        ],
        "brands": [
            "Harvest & Co",
            "Golden Field",
            "Meadowbrook",
            "Sunridge",
            "Orchard Lane",
            "Pure Pantry",
            "Wildflour",
            "Copper Kettle",
            "Greenstalk",
            "Hearth & Grain",
        ],
        "adjectives": [
            "Organic",
            "Artisan",
            "Small-Batch",
            "Farm-Fresh",
            "Premium",
            "Stone-Ground",
            "Cold-Pressed",
            "Handcrafted",
            "Natural",
            "Gourmet",
        ],
    },
}

DESCRIPTION_TEMPLATES: dict[str, list[str]] = {
    "electronics": [
        "The {brand} {adjective} {noun} combines dependable performance with everyday usability, making it easy to bring modern tech into your daily routine.",
        "Built with care, the {brand} {adjective} {noun} is designed for people who want reliable performance without a steep learning curve.",
    ],
    "clothing": [
        "The {brand} {adjective} {noun} is cut from quality materials and made to hold up wash after wash, wear after wear.",
        "Part of the {brand} {adjective} line, this {noun_lower} balances comfort and style for everyday wear.",
    ],
    "home-garden": [
        "The {brand} {adjective} {noun} brings a thoughtful mix of form and function to any room, built to be used every day.",
        "Designed by {brand}, this {adjective_lower} {noun_lower} makes an easy upgrade for a more comfortable home.",
    ],
    "sports": [
        "The {brand} {adjective} {noun} is built for consistent training, holding up to regular use without slowing you down.",
        "Whether you're just starting out or training seriously, the {brand} {adjective} {noun} is built to keep up.",
    ],
    "beauty": [
        "The {brand} {adjective} {noun} is formulated to fit easily into a daily routine, without unnecessary extras.",
        "A {adjective_lower} favourite from {brand}, this {noun_lower} is made to work well for regular, everyday use.",
    ],
    "toys": [
        "The {brand} {adjective} {noun} keeps kids engaged while quietly building focus, creativity, and hands-on skills.",
        "Made by {brand}, this {adjective_lower} {noun_lower} is a fun pick for playtime at home or on the go.",
    ],
    "food-grocery": [
        "The {brand} {adjective} {noun} is sourced with care and made for people who pay attention to what's on their table.",
        "A pantry favourite, this {adjective_lower} {noun_lower} from {brand} is made in small batches for consistent quality.",
    ],
}

# Books use a different shape (title/author/genre) so they get their own
# word pools instead of being forced into CATEGORY_THEMES.
BOOK_TITLE_NOUNS = [
    "Garden",
    "Storm",
    "Kingdom",
    "Journey",
    "Shadow",
    "Harbor",
    "Legacy",
    "Horizon",
    "Whisper",
    "Ember",
    "Labyrinth",
    "Orchard",
    "Tide",
    "Constellation",
    "Archive",
]
BOOK_TITLE_ADJECTIVES = [
    "Silent",
    "Hidden",
    "Last",
    "Forgotten",
    "Golden",
    "Distant",
    "Quiet",
    "Broken",
    "Endless",
    "Secret",
]
BOOK_GENRES = [
    "Literary Fiction",
    "Mystery & Thriller",
    "Science Fiction",
    "Fantasy",
    "Historical Fiction",
    "Self-Help",
    "Business",
    "Biography",
]
BOOK_PRICE_RANGE = (9.99, 27.99)
BOOK_SKU_CODE = "BOOK"

# Safety net: if seed_categories.CATEGORIES ever changes, this fails loudly
# at import time instead of KeyError-ing deep inside a loop later.
_ALL_CATEGORY_SLUGS = {c["slug"] for c in CATEGORIES}
_THEMED_SLUGS = set(CATEGORY_THEMES.keys()) | {"books"}
assert _THEMED_SLUGS == _ALL_CATEGORY_SLUGS, (
    "seed_products_data.py's product themes are out of sync with "
    "seed_categories.CATEGORIES — every category needs either a "
    "CATEGORY_THEMES entry or (for 'books') the dedicated book generator."
)


def _fill_template(template: str, *, brand: str, adjective: str, noun: str) -> str:
    return template.format(
        brand=brand,
        adjective=adjective,
        noun=noun,
        noun_lower=noun.lower(),
        adjective_lower=adjective.lower(),
    )


def _brand_code(text: str) -> str:
    """First few alphanumeric characters of a brand/author, for SKUs."""
    cleaned = re.sub(r"[^A-Za-z0-9]", "", text).upper()
    return cleaned[:4] or "GEN"


def _build_attributes(
    category_slug: str, *, brand: str, adjective: str
) -> dict[str, str]:
    if category_slug == "electronics":
        return {
            "Brand": brand,
            "Series": adjective,
            "Connectivity": random.choice(
                ["Bluetooth 5.3", "Wi-Fi 6", "USB-C", "Bluetooth 5.2"]
            ),
            "Warranty": "1 Year Limited",
        }
    if category_slug == "clothing":
        return {
            "Brand": brand,
            "Fit": adjective,
            "Material": random.choice(
                [
                    "100% Cotton",
                    "Cotton Blend",
                    "Wool Blend",
                    "Linen",
                    "Polyester Blend",
                ]
            ),
            "Care": random.choice(
                ["Machine wash cold", "Hand wash only", "Dry clean recommended"]
            ),
        }
    if category_slug == "home-garden":
        return {
            "Brand": brand,
            "Style": adjective,
            "Material": random.choice(
                ["Solid Wood", "Ceramic", "Stainless Steel", "Bamboo", "Cotton Blend"]
            ),
            "Care": random.choice(
                ["Wipe clean", "Machine washable cover", "Hand wash"]
            ),
        }
    if category_slug == "sports":
        return {
            "Brand": brand,
            "Level": adjective,
            "Material": random.choice(
                ["Aluminum", "Nylon", "Neoprene", "Rubber", "Polyester"]
            ),
            "Best For": random.choice(
                ["Indoor use", "Outdoor use", "All-terrain", "Home gym"]
            ),
        }
    if category_slug == "beauty":
        return {
            "Brand": brand,
            "Trait": adjective,
            "Skin/Hair Type": random.choice(
                ["All Types", "Dry", "Oily", "Combination", "Sensitive"]
            ),
            "Size": random.choice(["30ml", "50ml", "100ml", "15g"]),
        }
    if category_slug == "toys":
        return {
            "Brand": brand,
            "Style": adjective,
            "Age Range": random.choice(["3+", "5+", "6+", "8+", "Ages 3-8"]),
            "Batteries Required": random.choice(["No", "Yes (2 x AA, included)"]),
        }
    if category_slug == "food-grocery":
        return {
            "Brand": brand,
            "Style": adjective,
            "Diet": random.choice(
                ["Organic", "Non-GMO", "Vegan", "Gluten-Free", "Standard"]
            ),
            "Net Weight": random.choice(["250g", "500g", "1kg", "12oz", "6-pack"]),
        }
    return {
        "Brand": brand,
        "Style": adjective,
    }  # pragma: no cover — guarded by the assert above


def _generate_themed_product(
    category_slug: str,
    used_nouns: dict[str, set[str]],
    existing_skus: set[str],
    existing_slugs: set[str],
) -> dict:
    """Build one product dict for a non-book category."""
    theme = CATEGORY_THEMES[category_slug]

    available_nouns = [n for n in theme["nouns"] if n not in used_nouns[category_slug]]
    if not available_nouns:
        # Every base product type for this category has already been used in
        # this run (or across enough previous runs). Fall back to the full
        # noun list — a fresh brand + adjective pairing still keeps the
        # name/slug/SKU unique below, just with a repeated base item type.
        available_nouns = theme["nouns"]

    noun = random.choice(available_nouns)
    used_nouns[category_slug].add(noun)
    brand = random.choice(theme["brands"])
    adjective = random.choice(theme["adjectives"])

    name = f"{brand} {adjective} {noun}"
    template = random.choice(DESCRIPTION_TEMPLATES[category_slug])
    description = _fill_template(template, brand=brand, adjective=adjective, noun=noun)
    short_description = f"{adjective} {noun} from {brand}."

    slug = unique_slug(slugify(name), existing_slugs)
    sku = unique_sku(
        f"{theme['code']}-{_brand_code(brand)}-{random.randint(1000, 9999)}",
        existing_skus,
    )
    base_price = random_price(*theme["price_range"])

    return {
        "name": name,
        "slug": slug,
        "sku": sku,
        "base_price": base_price,
        "sale_price": maybe_sale_price(base_price),
        "short_description": short_description,
        "description": description,
        "attributes": _build_attributes(
            category_slug, brand=brand, adjective=adjective
        ),
    }


def _generate_book_product(
    used_nouns: dict[str, set[str]],
    existing_skus: set[str],
    existing_slugs: set[str],
) -> dict:
    """Books get their own generator: title/author/genre, not brand/noun."""
    available_nouns = [n for n in BOOK_TITLE_NOUNS if n not in used_nouns["books"]]
    if not available_nouns:
        available_nouns = BOOK_TITLE_NOUNS

    noun = random.choice(available_nouns)
    used_nouns["books"].add(noun)
    adjective = random.choice(BOOK_TITLE_ADJECTIVES)
    genre = random.choice(BOOK_GENRES)
    author = random_person_name()

    title = f"The {adjective} {noun}"
    short_description = f"A {genre} book by {author}."
    description = (
        f'"{title}" is a {genre.lower()} book by {author} that readers keep '
        f"recommending to friends — a {adjective.lower()} read you won't "
        f"want to put down."
    )

    slug = unique_slug(slugify(title), existing_slugs)
    sku = unique_sku(
        f"{BOOK_SKU_CODE}-{_brand_code(author)}-{random.randint(1000, 9999)}",
        existing_skus,
    )
    base_price = random_price(*BOOK_PRICE_RANGE)

    return {
        "name": title,
        "slug": slug,
        "sku": sku,
        "base_price": base_price,
        "sale_price": maybe_sale_price(base_price, chance=0.2),
        "short_description": short_description,
        "description": description,
        "attributes": {
            "Author": author,
            "Genre": genre,
            "Pages": str(random.randint(180, 460)),
            "Format": random.choice(["Paperback", "Hardcover", "Paperback"]),
        },
    }


async def _load_category_map(session: AsyncSession) -> dict[str, Category]:
    result = await session.execute(select(Category))
    category_map = {cat.slug: cat for cat in result.scalars().all()}
    if not category_map:
        raise RuntimeError(
            "No categories found. Run seed_categories.py (or seed_all.py) first."
        )
    return category_map


async def seed_products(
    session: AsyncSession,
    vendors: list[SeededVendor],
    category_map: dict[str, Category] | None = None,
    products_per_vendor: int = 10,
) -> list[Product]:
    """
    Create `products_per_vendor` new products for each vendor in `vendors`.

    `category_map` (slug -> Category) is normally handed down from
    seed_categories() within the same seed_all.py run. When this script runs
    standalone, it's fetched fresh from the database instead.
    """
    step(
        f"📦 Creating {products_per_vendor} products for each of {len(vendors)} vendors…"
    )

    if category_map is None:
        category_map = await _load_category_map(session)

    existing_skus = await get_existing_product_skus(session)
    existing_slugs = await get_existing_product_slugs(session)
    used_nouns: dict[str, set[str]] = defaultdict(set)

    created: list[Product] = []
    for seeded_vendor in vendors:
        category = category_map[seeded_vendor.specialty_slug]
        image_url = CATEGORY_IMAGES.get(seeded_vendor.specialty_slug, "")

        for _ in range(products_per_vendor):
            if seeded_vendor.specialty_slug == "books":
                pdata = _generate_book_product(
                    used_nouns, existing_skus, existing_slugs
                )
            else:
                pdata = _generate_themed_product(
                    seeded_vendor.specialty_slug,
                    used_nouns,
                    existing_skus,
                    existing_slugs,
                )

            product = Product(
                vendor_id=seeded_vendor.user.id,
                category_id=category.id,
                name=pdata["name"],
                slug=pdata["slug"],
                sku=pdata["sku"],
                base_price=pdata["base_price"],
                sale_price=pdata["sale_price"],
                short_description=pdata["short_description"],
                description=pdata["description"],
                is_active=True,
                is_featured=random.random() < 0.15,
                attributes=pdata["attributes"],
                average_rating=random_rating(),
                review_count=random.randint(0, 480),
            )
            session.add(product)
            await session.flush()

            session.add(
                ProductImage(
                    product_id=product.id,
                    url=image_url,
                    alt_text=pdata["name"],
                    is_primary=True,
                    sort_order=0,
                )
            )
            variant = ProductVariant(
                product_id=product.id,
                name="Default",
                sku=unique_sku(f"{product.sku}-DEFAULT", existing_skus),
                price_modifier=0,
                attributes={"option": "Default"},
                is_active=True,
            )
            session.add(variant)
            await session.flush()

            opening_quantity = random.randint(10, 300)
            inventory = Inventory(
                variant_id=variant.id,
                quantity_on_hand=opening_quantity,
                quantity_reserved=0,
                reorder_point=10,
                reorder_quantity=50,
            )
            session.add(inventory)
            await session.flush()
            session.add(
                InventoryTransaction(
                    inventory_id=inventory.id,
                    quantity=opening_quantity,
                    transaction_type=InventoryTransactionType.INITIAL_STOCK,
                    reference=f"SEED-{product.sku}",
                    notes="Initial stock created by the development seed script",
                )
            )
            created.append(product)

    await session.flush()
    success(f"{len(created)} products created.")
    return created


async def _run_standalone() -> None:
    """
    Standalone mode: top up EVERY existing vendor with `products_per_vendor`
    more products, assigning fresh random specialties for the run.

    (The orchestrated seed_all.py flow instead targets only the 10 vendors
    it just created — see seed_all.py — which is what keeps a full run at
    exactly 100 new products rather than growing every vendor's catalog
    every time.)
    """
    engine, factory = build_engine_and_factory()
    async with factory() as session:
        result = await session.execute(select(User).where(User.role == UserRole.VENDOR))
        vendor_users = list(result.scalars().all())
        if not vendor_users:
            print("No vendors found. Run seed_vendors_data.py (or seed_all.py) first.")
            await engine.dispose()
            return

        category_slugs = list(CATEGORY_THEMES.keys()) + ["books"]
        random.shuffle(category_slugs)
        vendors = [
            SeededVendor(user=u, specialty_slug=category_slugs[i % len(category_slugs)])
            for i, u in enumerate(vendor_users)
        ]

        await seed_products(session, vendors=vendors)
        await session.commit()
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(_run_standalone())
