"""
Elasticsearch service for product full-text search.

Provides:
  - create_product_index()  – create index with analysers and mappings
  - index_product()         – upsert a product document
  - delete_product()        – remove a product document
  - search_products()       – full-text search with filtering and pagination
  - bulk_index_products()   – efficiently re-index all products

Architecture note:
  - ES is used for search; PostgreSQL remains the system of record.
  - On ES unavailability, ProductRepository.search() serves as SQL fallback.
  - Index is rebuilt nightly via a Celery periodic task.
"""

from __future__ import annotations

import json
import logging
from typing import Any
from uuid import UUID

import httpx

from app.core.config.settings import settings
from app.models.catalog.product import Product

logger = logging.getLogger(__name__)

ES_INDEX = settings.ELASTICSEARCH_PRODUCT_INDEX
ES_BASE = settings.ELASTICSEARCH_URL.rstrip("/")

# ── Index mapping ─────────────────────────────────────────────────────────────
PRODUCT_INDEX_MAPPING = {
    "settings": {
        "number_of_shards": 2,
        "number_of_replicas": 1,
        "analysis": {
            "analyzer": {
                "product_analyzer": {
                    "type": "custom",
                    "tokenizer": "standard",
                    "filter": ["lowercase", "asciifolding", "stop", "product_shingle"],
                },
                "product_search_analyzer": {
                    "type": "custom",
                    "tokenizer": "standard",
                    "filter": ["lowercase", "asciifolding", "stop"],
                },
            },
            "filter": {
                "product_shingle": {
                    "type": "shingle",
                    "min_shingle_size": 2,
                    "max_shingle_size": 3,
                }
            },
        },
    },
    "mappings": {
        "properties": {
            "id": {"type": "keyword"},
            "name": {
                "type": "text",
                "analyzer": "product_analyzer",
                "search_analyzer": "product_search_analyzer",
                "boost": 3.0,
            },
            "slug": {"type": "keyword"},
            "description": {"type": "text", "analyzer": "product_analyzer"},
            "short_description": {
                "type": "text",
                "analyzer": "product_analyzer",
                "boost": 1.5,
            },
            "sku": {"type": "keyword", "boost": 2.0},
            "category_id": {"type": "keyword"},
            "category_name": {"type": "keyword"},
            "vendor_id": {"type": "keyword"},
            "base_price": {"type": "scaled_float", "scaling_factor": 100},
            "sale_price": {"type": "scaled_float", "scaling_factor": 100},
            "is_active": {"type": "boolean"},
            "is_featured": {"type": "boolean"},
            "average_rating": {"type": "float"},
            "review_count": {"type": "integer"},
            "view_count": {"type": "integer"},
            "attributes": {"type": "object", "enabled": False},
            "primary_image_url": {"type": "keyword", "index": False},
            "created_at": {"type": "date"},
        }
    },
}


# ── Client factory ────────────────────────────────────────────────────────────
def _get_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(base_url=ES_BASE, timeout=10.0)


def build_product_document(product: Product) -> dict[str, Any]:

    primary_image = next(
        (img.url for img in product.images if img.is_primary),
        product.images[0].url if product.images else None,
    )

    return {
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
        "sale_price": (float(product.sale_price) if product.sale_price else None),
        "is_active": product.is_active,
        "is_featured": product.is_featured,
        "average_rating": float(product.average_rating),
        "review_count": product.review_count,
        "view_count": product.view_count,
        "attributes": product.attributes,
        "primary_image_url": primary_image,
        "created_at": product.created_at.isoformat(),
    }


# ── Index management ──────────────────────────────────────────────────────────
async def create_product_index(recreate: bool = False) -> bool:
    """
    Create the products index with custom mappings and analysers.
    If recreate=True, deletes and recreates the index (use with caution in prod).
    """
    try:
        async with _get_client() as client:
            if recreate:
                await client.delete(f"/{ES_INDEX}", ignore_errors=True)

            resp = await client.put(f"/{ES_INDEX}", json=PRODUCT_INDEX_MAPPING)
            if resp.status_code in (200, 400):  # 400 = already exists
                logger.info("ES index '%s' ready", ES_INDEX)
                return True
            logger.warning("ES index creation returned %d", resp.status_code)
            return False
    except Exception as exc:
        logger.warning("Could not create ES index: %s", exc)
        return False


# ── Document operations ───────────────────────────────────────────────────────
async def index_product(doc: dict[str, Any]) -> bool:
    """
    Upsert a product document into Elasticsearch.
    doc must include an 'id' field (UUID string).
    """
    product_id = doc.get("id")
    if not product_id:
        return False
    try:
        async with _get_client() as client:
            resp = await client.put(f"/{ES_INDEX}/_doc/{product_id}", json=doc)
            return resp.status_code in (200, 201)
    except Exception as exc:
        logger.warning("ES index_product failed for %s: %s", product_id, exc)
        return False


async def delete_product(product_id: str | UUID) -> bool:
    """Remove a product document from the index."""
    try:
        async with _get_client() as client:
            resp = await client.delete(f"/{ES_INDEX}/_doc/{product_id}")
            return resp.status_code in (200, 404)
    except Exception as exc:
        logger.warning("ES delete_product failed for %s: %s", product_id, exc)
        return False


async def bulk_index_products(docs: list[dict[str, Any]]) -> tuple[int, int]:
    """
    Bulk upsert products using the ES _bulk API.
    Returns (successful, failed) counts.
    """
    if not docs:
        return 0, 0
    try:
        # Build NDJSON bulk body
        lines: list[str] = []
        for doc in docs:
            lines.append(f'{{"index": {{"_id": "{doc["id"]}"}}}}\n')
            lines.append(json.dumps(doc) + "\n")
        body = "".join(lines)

        async with _get_client() as client:
            resp = await client.post(
                f"/{ES_INDEX}/_bulk",
                content=body,
                headers={"Content-Type": "application/x-ndjson"},
            )
            data = resp.json()
            if data.get("errors"):
                failed = sum(
                    1
                    for item in data.get("items", [])
                    if item.get("index", {}).get("error")
                )
                return len(docs) - failed, failed
            return len(docs), 0
    except Exception as exc:
        logger.error("ES bulk indexing failed: %s", exc)
        return 0, len(docs)


# ── Search ────────────────────────────────────────────────────────────────────
async def search_products(
    query: str | None = None,
    category_id: str | None = None,
    min_price: float | None = None,
    max_price: float | None = None,
    is_featured: bool | None = None,
    sort_by: str = "created_at",
    sort_dir: str = "desc",
    page: int = 1,
    page_size: int = 20,
) -> dict[str, Any] | None:
    """
    Execute a full-text search + filtered query against Elasticsearch.
    Returns None if ES is unavailable (caller falls back to SQL).
    """
    from_ = (page - 1) * page_size

    # ── Query construction ─────────────────────────────────────────────────────
    must: list[dict] = [{"term": {"is_active": True}}]
    filter_clauses: list[dict] = []

    if query:
        must.append(
            {
                "multi_match": {
                    "query": query,
                    "fields": [
                        "name^3",
                        "short_description^1.5",
                        "description",
                        "sku^2",
                    ],
                    "type": "best_fields",
                    "fuzziness": "AUTO",
                    "prefix_length": 2,
                }
            }
        )

    if category_id:
        filter_clauses.append({"term": {"category_id": category_id}})
    if is_featured is not None:
        filter_clauses.append({"term": {"is_featured": is_featured}})

    price_range: dict[str, Any] = {}
    if min_price is not None:
        price_range["gte"] = min_price
    if max_price is not None:
        price_range["lte"] = max_price
    if price_range:
        filter_clauses.append({"range": {"base_price": price_range}})

    es_query: dict[str, Any] = {
        "bool": {
            "must": must,
            **({"filter": filter_clauses} if filter_clauses else {}),
        }
    }

    # ── Sort ──────────────────────────────────────────────────────────────────
    SORT_FIELD_MAP = {
        "created_at": "created_at",
        "base_price": "base_price",
        "average_rating": "average_rating",
        "view_count": "view_count",
    }
    sort_field = SORT_FIELD_MAP.get(sort_by, "created_at")

    body = {
        "query": es_query,
        "sort": [{sort_field: {"order": sort_dir}}, "_score"],
        "from": from_,
        "size": page_size,
        "_source": [
            "id",
            "name",
            "slug",
            "base_price",
            "sale_price",
            "average_rating",
            "review_count",
            "is_featured",
            "primary_image_url",
        ],
        "highlight": {
            "fields": {"name": {}, "description": {"fragment_size": 150}},
            "pre_tags": ["<mark>"],
            "post_tags": ["</mark>"],
        },
    }

    try:
        async with _get_client() as client:
            resp = await client.post(f"/{ES_INDEX}/_search", json=body)
            if not resp.is_success:
                return None
            data = resp.json()
            hits = data.get("hits", {})
            total = hits.get("total", {}).get("value", 0)
            items = [
                {
                    **h["_source"],
                    "_score": h.get("_score", 0),
                    "_highlight": h.get("highlight", {}),
                }
                for h in hits.get("hits", [])
            ]
            return {
                "items": items,
                "total": total,
                "page": page,
                "page_size": page_size,
                "pages": (total + page_size - 1) // page_size,
            }
    except Exception as exc:
        logger.warning("ES search failed: %s", exc)
        return None
