"""Product domain repository."""

from decimal import Decimal
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.catalog.product import Product
from app.models.catalog.product_variant import ProductVariant
from app.repositories.base import BaseRepository


class ProductRepository(BaseRepository[Product]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(Product, db)

    async def get_by_slug(self, slug: str) -> Product | None:
        result = await self._db.execute(
            select(Product)
            .where(Product.slug == slug, Product.is_active)
            .options(
                selectinload(Product.images),
                selectinload(Product.variants),
                selectinload(Product.category),
                selectinload(ProductVariant.inventory),
            )
        )
        return result.scalar_one_or_none()

    async def get_with_details(self, product_id: UUID) -> Product | None:
        result = await self._db.execute(
            select(Product)
            .where(Product.id == product_id)
            .options(
                selectinload(Product.images),
                selectinload(Product.variants),
                selectinload(Product.category),
                selectinload(ProductVariant.inventory),
                selectinload(Product.reviews),
            )
        )
        return result.scalar_one_or_none()

    async def search(
        self,
        *,
        query: str | None = None,
        category_id: UUID | None = None,
        min_price: Decimal | None = None,
        max_price: Decimal | None = None,
        is_featured: bool | None = None,
        vendor_id: UUID | None = None,
        page: int = 1,
        page_size: int = 20,
        sort_by: str = "created_at",
        sort_dir: str = "desc",
    ) -> dict:
        """
        Full-featured product search with filters.
        Elasticsearch handles full-text search for production;
        this SQL fallback is used when ES is unavailable.
        """
        filters = [Product.is_active]

        if query:
            filters.append(
                or_(
                    Product.name.ilike(f"%{query}%"),
                    Product.description.ilike(f"%{query}%"),
                    Product.sku.ilike(f"%{query}%"),
                )
            )
        if category_id:
            filters.append(Product.category_id == category_id)
        if min_price is not None:
            filters.append(Product.base_price >= min_price)
        if max_price is not None:
            filters.append(Product.base_price <= max_price)
        if is_featured is not None:
            filters.append(Product.is_featured == is_featured)
        if vendor_id:
            filters.append(Product.vendor_id == vendor_id)

        sort_col = getattr(Product, sort_by, Product.created_at)
        order = sort_col.desc() if sort_dir == "desc" else sort_col.asc()

        return await self.paginate(
            page=page,
            page_size=page_size,
            filters=filters,
            order_by=order,
            options=[
                selectinload(Product.images),
                selectinload(Product.variants),
                selectinload(ProductVariant.inventory),
            ],
        )

    async def increment_view_count(self, product_id: UUID) -> None:
        from sqlalchemy import update

        await self._db.execute(
            update(Product)
            .where(Product.id == product_id)
            .values(view_count=Product.view_count + 1)
        )

    async def get_featured(self, limit: int = 10) -> list[Product]:
        result = await self._db.execute(
            select(Product)
            .where(Product.is_featured, Product.is_active)
            .options(selectinload(Product.images))
            .order_by(Product.view_count.desc())
            .limit(limit)
        )
        return list(result.scalars().all())

    async def get_by_ids(self, ids: list[UUID]) -> list[Product]:
        result = await self._db.execute(select(Product).where(Product.id.in_(ids)))
        return list(result.scalars().all())
