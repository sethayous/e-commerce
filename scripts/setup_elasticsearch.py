#!/usr/bin/env python3
"""
Elasticsearch setup and product re-indexing script.

Usage:
    # Initial setup (create index with mappings)
    docker compose exec api python scripts/setup_elasticsearch.py --init

    # Rebuild index from PostgreSQL (full re-index)
    docker compose exec api python scripts/setup_elasticsearch.py --reindex

    # Both: recreate index and re-index all products
    docker compose exec api python scripts/setup_elasticsearch.py --init --reindex --recreate
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


async def init_index(recreate: bool = False) -> None:
    from app.services.search_service import ES_INDEX, create_product_index

    print(
        f"{'Recreating' if recreate else 'Creating'} Elasticsearch index '{ES_INDEX}'…"
    )
    success = await create_product_index(recreate=recreate)
    if success:
        print(f"✅ Index '{ES_INDEX}' is ready")
    else:
        print("⚠️  Index may already exist or ES is unavailable")


async def reindex_all() -> None:
    from sqlalchemy import select
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from sqlalchemy.orm import selectinload

    from app.core.config.settings import settings
    from app.models.catalog.product import Product
    from app.services.search_service import bulk_index_products

    print("Loading products from PostgreSQL…")
    engine = create_async_engine(settings.ASYNC_DATABASE_URL, echo=False)
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async with factory() as session:
        result = await session.execute(
            select(Product)
            .where(Product.is_active)
            .options(
                selectinload(Product.category),
                selectinload(Product.images),
            )
        )
        products = result.scalars().all()

    await engine.dispose()

    if not products:
        print("No active products found.")
        return

    print(f"  Found {len(products)} active products")

    # Build ES documents
    docs = []
    for product in products:
        primary_image = next(
            (img.url for img in product.images if img.is_primary),
            product.images[0].url if product.images else None,
        )
        docs.append(
            {
                "id": str(product.id),
                "name": product.name,
                "slug": product.slug,
                "description": product.description or "",
                "short_description": product.short_description or "",
                "sku": product.sku,
                "category_id": str(product.category_id),
                "category_name": product.category.name if product.category else "",
                "vendor_id": str(product.vendor_id),
                "base_price": float(product.base_price),
                "sale_price": float(product.sale_price) if product.sale_price else None,
                "is_active": product.is_active,
                "is_featured": product.is_featured,
                "average_rating": float(product.average_rating),
                "review_count": product.review_count,
                "view_count": product.view_count,
                "attributes": product.attributes,
                "primary_image_url": primary_image,
                "created_at": product.created_at.isoformat(),
            }
        )

    # Bulk index in batches of 100
    batch_size = 100
    total_ok, total_fail = 0, 0

    for i in range(0, len(docs), batch_size):
        batch = docs[i : i + batch_size]
        ok, fail = await bulk_index_products(batch)
        total_ok += ok
        total_fail += fail
        print(f"  Batch {i // batch_size + 1}: {ok} indexed, {fail} failed")

    print(f"\n✅ Re-indexing complete: {total_ok} succeeded, {total_fail} failed")


async def verify_index() -> None:
    """Quick health check — query ES for the index stats."""
    import httpx

    from app.services.search_service import ES_BASE, ES_INDEX

    try:
        async with httpx.AsyncClient(base_url=ES_BASE, timeout=5.0) as client:
            resp = await client.get(f"/{ES_INDEX}/_stats")
            if resp.is_success:
                stats = resp.json()
                doc_count = stats["_all"]["total"]["docs"]["count"]
                store_size = stats["_all"]["total"]["store"]["size_in_bytes"]
                print(
                    f"✅ Index '{ES_INDEX}': {doc_count:,} documents, {store_size / 1024:.1f} KB"
                )
            else:
                print(f"⚠️  ES returned {resp.status_code}")
    except Exception as exc:
        print(f"❌ Could not connect to Elasticsearch: {exc}")


async def test_search(query: str = "laptop") -> None:
    """Test the search service with a sample query."""
    from app.services.search_service import search_products

    print(f"Testing search: '{query}'…")
    result = await search_products(query=query, page=1, page_size=5)
    if result:
        print(f"  Found {result['total']} results:")
        for item in result["items"]:
            print(f"    • {item['name']} — ${item.get('base_price', '?')}")
    else:
        print("  No results or ES unavailable")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Elasticsearch management for PhsarKhmerSmart E-Commerce"
    )
    parser.add_argument("--init", action="store_true", help="Create the products index")
    parser.add_argument(
        "--recreate",
        action="store_true",
        help="Delete and recreate the index (use with --init)",
    )
    parser.add_argument(
        "--reindex",
        action="store_true",
        help="Bulk re-index all products from PostgreSQL",
    )
    parser.add_argument("--verify", action="store_true", help="Check index stats")
    parser.add_argument("--search", metavar="QUERY", help="Test a search query")
    args = parser.parse_args()

    if not any(vars(args).values()):
        parser.print_help()
        return

    async def _run() -> None:
        if args.init:
            await init_index(recreate=args.recreate)
        if args.reindex:
            await reindex_all()
        if args.verify:
            await verify_index()
        if args.search:
            await test_search(args.search)

    asyncio.run(_run())


if __name__ == "__main__":
    main()
