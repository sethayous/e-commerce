"""Product aggregate persistence queries."""

from __future__ import annotations

from decimal import Decimal
from uuid import UUID

from sqlalchemy import or_, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.sql.elements import ColumnElement
from typing import Any, cast
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from sqlalchemy.orm.interfaces import ORMOption

from app.models.catalog.product import Product
from app.models.catalog.product_variant import ProductVariant
from app.repositories.base import BaseRepository, PageResult

_PRODUCT_SORT_COLUMNS = {
    "created_at": Product.created_at,
    "updated_at": Product.updated_at,
    "name": Product.name,
    "base_price": Product.base_price,
    "average_rating": Product.average_rating,
    "review_count": Product.review_count,
    "view_count": Product.view_count,
}


def _catalog_options(*, include_reviews: bool = False) -> list[ORMOption]:
    options: list[ORMOption] = [
        selectinload(Product.category),
        selectinload(Product.images),
        selectinload(Product.vendor),
        selectinload(Product.variants).selectinload(ProductVariant.inventory),
    ]
    if include_reviews:
        options.append(selectinload(Product.reviews))
    return options


class ProductRepository(BaseRepository[Product]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(Product, db)

    async def get_by_slug(
        self,
        slug: str,
        *,
        active_only: bool = True,
    ) -> Product | None:
        stmt = select(Product).where(Product.slug == slug.strip().lower())
        if active_only:
            stmt = stmt.where(Product.is_active.is_(True))
        stmt = stmt.options(*_catalog_options())

        result = await self._db.execute(stmt)
        return result.unique().scalar_one_or_none()

    async def get_with_details(
        self,
        product_id: UUID,
        *,
        active_only: bool = False,
        include_reviews: bool = True,
    ) -> Product | None:
        stmt = select(Product).where(Product.id == product_id)
        if active_only:
            stmt = stmt.where(Product.is_active.is_(True))
        stmt = stmt.options(*_catalog_options(include_reviews=include_reviews))

        result = await self._db.execute(stmt)
        return result.unique().scalar_one_or_none()

    async def search(
        self,
        *,
        query: str | None = None,
        category_id: UUID | None = None,
        min_price: Decimal | None = None,
        max_price: Decimal | None = None,
        is_featured: bool | None = None,
        vendor_id: UUID | None = None,
        active_only: bool = True,
        page: int = 1,
        page_size: int = 20,
        sort_by: str = "created_at",
        sort_dir: str = "desc",
    ) -> PageResult[Product]:
        filters: list[ColumnElement[bool]] = []
        if active_only:
            filters.append(Product.is_active.is_(True))

        if query and (term := query.strip()):
            pattern = f"%{term}%"
            filters.append(
                or_(
                    Product.name.ilike(pattern),
                    Product.description.ilike(pattern),
                    Product.short_description.ilike(pattern),
                    Product.sku.ilike(pattern),
                )
            )
        if category_id is not None:
            filters.append(Product.category_id == category_id)
        if min_price is not None:
            filters.append(Product.base_price >= min_price)
        if max_price is not None:
            filters.append(Product.base_price <= max_price)
        if is_featured is not None:
            filters.append(Product.is_featured.is_(is_featured))
        if vendor_id is not None:
            filters.append(Product.vendor_id == vendor_id)

        sort_column = _PRODUCT_SORT_COLUMNS.get(sort_by, Product.created_at)
        order_by = (
            sort_column.asc()
            if sort_dir.strip().lower() == "asc"
            else sort_column.desc()
        )

        return await self.paginate(
            page=page,
            page_size=page_size,
            filters=filters,
            order_by=order_by,
            options=_catalog_options(),
        )

    async def slug_exists(
        self,
        slug: str,
        *,
        exclude_id: UUID | None = None,
    ) -> bool:
        filters = [Product.slug == slug.strip().lower()]
        if exclude_id is not None:
            filters.append(Product.id != exclude_id)
        return await self.exists(filters)

    async def sku_exists(
        self,
        sku: str,
        *,
        exclude_id: UUID | None = None,
    ) -> bool:
        filters = [Product.sku == sku.strip()]
        if exclude_id is not None:
            filters.append(Product.id != exclude_id)
        return await self.exists(filters)

    async def increment_view_count(self, product_id: UUID) -> bool:
        result = await self._db.execute(
            update(Product)
            .where(Product.id == product_id)
            .values(view_count=Product.view_count + 1)
        )
        await self._db.flush()
        return bool(cast(CursorResult[Any], result).rowcount)

    async def get_featured(self, *, limit: int = 10) -> list[Product]:
        return await self.get_all(
            filters=[
                Product.is_featured.is_(True),
                Product.is_active.is_(True),
            ],
            order_by=Product.view_count.desc(),
            options=[selectinload(Product.images)],
            limit=limit,
        )

    async def get_by_ids(
        self,
        product_ids: list[UUID],
        *,
        active_only: bool = False,
        include_catalog: bool = True,
    ) -> list[Product]:
        if not product_ids:
            return []

        stmt = select(Product).where(Product.id.in_(product_ids))
        if active_only:
            stmt = stmt.where(Product.is_active.is_(True))
        if include_catalog:
            stmt = stmt.options(*_catalog_options())

        result = await self._db.execute(stmt)
        products = list(result.unique().scalars().all())
        by_id = {product.id: product for product in products}
        return [by_id[product_id] for product_id in product_ids if product_id in by_id]
