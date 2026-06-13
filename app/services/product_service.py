"""
Product service.

Orchestrates product lifecycle: create, update, soft-delete,
slug generation, Elasticsearch indexing, and inventory seeding.
"""

from __future__ import annotations

import re
import unicodedata
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions.http import ForbiddenException, NotFoundException
from app.models.catalog.product import Product
from app.models.enums.user import UserRole
from app.models.inventory.inventory import Inventory
from app.repositories.product_repository import ProductRepository
from app.schemas.product import ProductCreateRequest, ProductUpdateRequest


def _slugify(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    text = text.encode("ascii", "ignore").decode("ascii")
    text = re.sub(r"[^\w\s-]", "", text.lower())
    return re.sub(r"[\s_-]+", "-", text).strip("-")


async def _unique_slug(base: str, repo: ProductRepository) -> str:
    slug = _slugify(base)
    candidate, counter = slug, 1
    while await repo.get_by_slug(candidate):
        candidate = f"{slug}-{counter}"
        counter += 1
    return candidate


class ProductService:
    def __init__(self, db: AsyncSession) -> None:
        self._db = db
        self._repo = ProductRepository(db)

    async def get_by_slug(self, slug: str) -> Product:
        product = await self._repo.get_by_slug(slug)
        if not product:
            raise NotFoundException("Product", slug)
        await self._repo.increment_view_count(product.id)
        return product

    async def get_by_id(self, product_id: UUID) -> Product:
        product = await self._repo.get_with_details(product_id)
        if not product:
            raise NotFoundException("Product", product_id)
        return product

    async def create(self, payload: ProductCreateRequest, vendor_id: UUID) -> Product:
        slug = await _unique_slug(payload.name, self._repo)
        product = await self._repo.create(
            vendor_id=vendor_id,
            category_id=payload.category_id,
            name=payload.name,
            slug=slug,
            description=payload.description,
            short_description=payload.short_description,
            base_price=payload.base_price,
            sale_price=payload.sale_price,
            sku=payload.sku,
            weight_kg=payload.weight_kg,
            is_featured=payload.is_featured,
            attributes=payload.attributes,
            meta_title=payload.meta_title,
            meta_description=payload.meta_description,
        )
        self._db.add(Inventory(product_id=product.id, quantity_available=0))
        await self._db.flush()
        await self._index_product(product)
        return product

    async def update(
        self, product_id: UUID, payload: ProductUpdateRequest, actor
    ) -> Product:
        product = await self._repo.get_or_raise(product_id)
        if actor.role == UserRole.VENDOR and product.vendor_id != actor.id:
            raise ForbiddenException("You can only edit your own products")
        update_data = payload.model_dump(exclude_none=True)
        if "name" in update_data:
            update_data["slug"] = await _unique_slug(update_data["name"], self._repo)
        product = await self._repo.update(product, **update_data)
        await self._index_product(product)
        return product

    async def soft_delete(self, product_id: UUID, actor) -> None:
        product = await self._repo.get_or_raise(product_id)
        if actor.role == UserRole.VENDOR and product.vendor_id != actor.id:
            raise ForbiddenException("You can only delete your own products")
        await self._repo.update(product, is_active=False)
        await self._deindex_product(product_id)

    async def update_stock(self, product_id: UUID, quantity_delta: int) -> Inventory:
        from sqlalchemy import select, update

        result = await self._db.execute(
            select(Inventory).where(Inventory.product_id == product_id)
        )
        inventory = result.scalar_one_or_none()
        if not inventory:
            raise NotFoundException("Inventory", product_id)
        new_qty = max(0, inventory.quantity_available + quantity_delta)
        await self._db.execute(
            update(Inventory)
            .where(Inventory.product_id == product_id)
            .values(quantity_available=new_qty)
        )
        await self._db.flush()
        await self._db.refresh(inventory)
        return inventory

    async def _index_product(self, product: Product) -> None:
        try:
            import httpx

            from app.core.config.settings import settings

            doc = {
                "id": str(product.id),
                "name": product.name,
                "slug": product.slug,
                "description": product.description or "",
                "sku": product.sku,
                "base_price": float(product.base_price),
                "is_active": product.is_active,
            }
            async with httpx.AsyncClient(timeout=1.0) as client:
                await client.put(
                    f"{settings.ELASTICSEARCH_URL}/{settings.ELASTICSEARCH_PRODUCT_INDEX}/_doc/{product.id}",
                    json=doc,
                )
        except Exception:
            pass

    async def _deindex_product(self, product_id: UUID) -> None:
        try:
            import httpx

            from app.core.config.settings import settings

            async with httpx.AsyncClient(timeout=1.0) as client:
                await client.delete(
                    f"{settings.ELASTICSEARCH_URL}/{settings.ELASTICSEARCH_PRODUCT_INDEX}/_doc/{product_id}"
                )
        except Exception:
            pass
