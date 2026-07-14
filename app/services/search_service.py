"""Elasticsearch adapter for product full-text search.

PostgreSQL remains the source of truth. These functions return ``None`` on
search-cluster unavailability so callers can fall back to ProductRepository.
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

ES_INDEX = getattr(settings, "ELASTICSEARCH_PRODUCT_INDEX", "products")
ES_BASE = str(
    getattr(settings, "ELASTICSEARCH_URL", "http://elasticsearch:9200")
).rstrip("/")

PRODUCT_INDEX_MAPPING = {
    "settings": {
        "number_of_shards": int(
            getattr(settings, "ELASTICSEARCH_PRODUCT_SHARDS", 1)
        ),
        "number_of_replicas": int(
            getattr(settings, "ELASTICSEARCH_PRODUCT_REPLICAS", 0)
        ),
        "analysis": {
            "analyzer": {
                "product_analyzer": {
                    "type": "custom",
                    "tokenizer": "standard",
                    "filter": [
                        "lowercase",
                        "asciifolding",
                        "stop",
                        "product_shingle",
                    ],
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
            },
            "slug": {"type": "keyword"},
            "description": {"type": "text", "analyzer": "product_analyzer"},
            "short_description": {
                "type": "text",
                "analyzer": "product_analyzer",
            },
            "sku": {"type": "keyword"},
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
            "primary_image": {"type": "keyword", "index": False},
            "created_at": {"type": "date"},
        }
    },
}


def _get_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        base_url=ES_BASE,
        timeout=httpx.Timeout(10.0),
    )


def build_product_document(product: Product) -> dict[str, Any]:
    primary_image = next(
        (image.url for image in product.images if image.is_primary),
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
        "sale_price": float(product.sale_price) if product.sale_price else None,
        "is_active": product.is_active,
        "is_featured": product.is_featured,
        "average_rating": float(product.average_rating),
        "review_count": product.review_count,
        "view_count": product.view_count,
        "attributes": product.attributes,
        "primary_image": primary_image,
        "created_at": product.created_at.isoformat(),
    }


async def create_product_index(recreate: bool = False) -> bool:
    try:
        async with _get_client() as client:
            exists_response = await client.head(f"/{ES_INDEX}")
            exists = exists_response.status_code == 200

            if recreate and exists:
                delete_response = await client.delete(f"/{ES_INDEX}")
                if delete_response.status_code not in {200, 202, 404}:
                    logger.warning(
                        "Could not delete Elasticsearch index %s: %s",
                        ES_INDEX,
                        delete_response.text,
                    )
                    return False
                exists = False

            if exists:
                return True

            response = await client.put(
                f"/{ES_INDEX}",
                json=PRODUCT_INDEX_MAPPING,
            )
            if response.status_code in {200, 201}:
                return True
            logger.warning(
                "Elasticsearch index creation failed (%s): %s",
                response.status_code,
                response.text,
            )
            return False
    except (httpx.HTTPError, ValueError):
        logger.warning("Elasticsearch index creation failed", exc_info=True)
        return False


async def index_product(document: dict[str, Any]) -> bool:
    product_id = document.get("id")
    if not product_id:
        return False
    try:
        async with _get_client() as client:
            response = await client.put(
                f"/{ES_INDEX}/_doc/{product_id}",
                json=document,
                params={"refresh": "false"},
            )
            return response.status_code in {200, 201}
    except httpx.HTTPError:
        logger.warning("Elasticsearch product indexing failed", exc_info=True)
        return False


async def delete_product(product_id: str | UUID) -> bool:
    try:
        async with _get_client() as client:
            response = await client.delete(
                f"/{ES_INDEX}/_doc/{product_id}",
                params={"refresh": "false"},
            )
            return response.status_code in {200, 404}
    except httpx.HTTPError:
        logger.warning("Elasticsearch product deletion failed", exc_info=True)
        return False


async def bulk_index_products(
    documents: list[dict[str, Any]],
) -> tuple[int, int]:
    if not documents:
        return 0, 0

    lines: list[str] = []
    for document in documents:
        product_id = document.get("id")
        if not product_id:
            continue
        lines.append(
            json.dumps(
                {"index": {"_index": ES_INDEX, "_id": product_id}},
                separators=(",", ":"),
            )
        )
        lines.append(json.dumps(document, default=str, separators=(",", ":")))
    if not lines:
        return 0, len(documents)

    body = "\n".join(lines) + "\n"
    try:
        async with _get_client() as client:
            response = await client.post(
                "/_bulk",
                content=body,
                headers={"Content-Type": "application/x-ndjson"},
            )
            if not response.is_success:
                return 0, len(documents)
            data = response.json()
            failed = sum(
                1
                for item in data.get("items", [])
                if item.get("index", {}).get("error")
            )
            submitted = len(data.get("items", []))
            return submitted - failed, len(documents) - submitted + failed
    except (httpx.HTTPError, ValueError):
        logger.warning("Elasticsearch bulk indexing failed", exc_info=True)
        return 0, len(documents)


async def search_products(
    query: str | None = None,
    category_id: str | UUID | None = None,
    min_price: float | None = None,
    max_price: float | None = None,
    is_featured: bool | None = None,
    sort_by: str = "created_at",
    sort_dir: str = "desc",
    page: int = 1,
    page_size: int = 20,
) -> dict[str, Any] | None:
    if page < 1 or not 1 <= page_size <= 100:
        raise ValueError("page must be >= 1 and page_size must be between 1 and 100")
    if min_price is not None and max_price is not None and min_price > max_price:
        raise ValueError("min_price cannot exceed max_price")
    if sort_dir not in {"asc", "desc"}:
        raise ValueError("sort_dir must be 'asc' or 'desc'")

    must: list[dict[str, Any]] = [{"term": {"is_active": True}}]
    filters: list[dict[str, Any]] = []

    normalized_query = query.strip() if query else ""
    if normalized_query:
        must.append(
            {
                "multi_match": {
                    "query": normalized_query,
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
    if category_id is not None:
        filters.append({"term": {"category_id": str(category_id)}})
    if is_featured is not None:
        filters.append({"term": {"is_featured": is_featured}})

    price_range: dict[str, float] = {}
    if min_price is not None:
        price_range["gte"] = min_price
    if max_price is not None:
        price_range["lte"] = max_price
    if price_range:
        filters.append({"range": {"base_price": price_range}})

    sort_fields = {
        "created_at": "created_at",
        "base_price": "base_price",
        "average_rating": "average_rating",
        "view_count": "view_count",
    }
    selected_sort = sort_fields.get(sort_by, "created_at")
    body: dict[str, Any] = {
        "query": {
            "bool": {
                "must": must,
                **({"filter": filters} if filters else {}),
            }
        },
        "sort": [{selected_sort: {"order": sort_dir}}],
        "from": (page - 1) * page_size,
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
            "primary_image",
        ],
    }
    if normalized_query:
        body["highlight"] = {
            "fields": {
                "name": {},
                "description": {"fragment_size": 150},
            },
            "pre_tags": ["<mark>"],
            "post_tags": ["</mark>"],
        }

    try:
        async with _get_client() as client:
            response = await client.post(
                f"/{ES_INDEX}/_search",
                json=body,
            )
            if not response.is_success:
                return None
            data = response.json()
    except (httpx.HTTPError, ValueError):
        logger.warning("Elasticsearch search failed", exc_info=True)
        return None

    hits = data.get("hits", {})
    total_data = hits.get("total", 0)
    total = (
        int(total_data.get("value", 0))
        if isinstance(total_data, dict)
        else int(total_data or 0)
    )
    items = [
        {
            **hit.get("_source", {}),
            "_score": hit.get("_score"),
            "_highlight": hit.get("highlight", {}),
        }
        for hit in hits.get("hits", [])
    ]
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": (total + page_size - 1) // page_size,
    }


class SearchService:
    """Class facade for dependency-injected callers."""

    create_product_index = staticmethod(create_product_index)
    index_product = staticmethod(index_product)
    delete_product = staticmethod(delete_product)
    bulk_index_products = staticmethod(bulk_index_products)
    search_products = staticmethod(search_products)
    build_product_document = staticmethod(build_product_document)
