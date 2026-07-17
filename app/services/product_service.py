"""Product lifecycle service."""

from __future__ import annotations

import logging
from decimal import Decimal
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions.http import (
    ConflictException,
    ForbiddenException,
    NotFoundException,
    ValidationException,
)
from app.models.auth.user import User
from app.models.catalog.product import Product
from app.models.enums.inventory import InventoryTransactionType
from app.models.enums.user import UserRole
from app.models.inventory.inventory import Inventory
from app.repositories.base import PageResult
from app.repositories.category_repository import CategoryRepository
from app.repositories.product_repository import ProductRepository
from app.repositories.user_repository import UserRepository
from app.schemas.inventory import InventoryAdjustmentRequest
from app.schemas.product import ProductCreateRequest, ProductUpdateRequest
from app.services.common import actor_id, actor_role, slugify
from app.services.inventory_service import InventoryService

logger = logging.getLogger(__name__)


async def _unique_slug(
    base: str,
    repo: ProductRepository,
    *,
    exclude_id: UUID | None = None,
) -> str:
    root = slugify(base) or "product"
    candidate = root
    counter = 2
    while await repo.slug_exists(candidate, exclude_id=exclude_id):
        candidate = f"{root}-{counter}"
        counter += 1
    return candidate


class ProductService:
    """Manage products; variant and stock creation belong to dedicated services."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db
        self._products = ProductRepository(db)
        self._categories = CategoryRepository(db)
        self._users = UserRepository(db)
        self._inventory = InventoryService(db)

    async def get_by_slug(
        self,
        slug: str,
        *,
        track_view: bool = True,
    ) -> Product:
        product = await self._products.get_by_slug(slug, active_only=True)
        if product is None:
            raise NotFoundException("Product", slug)
        if track_view:
            await self._products.increment_view_count(product.id)
        return product

    async def get_by_id(
        self,
        product_id: UUID,
        *,
        active_only: bool = False,
    ) -> Product:
        product = await self._products.get_with_details(
            product_id,
            active_only=active_only,
        )
        if product is None:
            raise NotFoundException("Product", product_id)
        return product

    async def search(
        self,
        **filters,
    ) -> PageResult[Product]:
        return await self._products.search(**filters)

    async def storefront(
        self,
        username: str,
        *,
        page: int = 1,
        page_size: int = 24,
        sort_by: str = "created_at",
        sort_dir: str = "desc",
    ) -> dict:
        vendor = await self._users.get_by_username(username)
        if vendor is None or vendor.role != UserRole.VENDOR or not vendor.is_active:
            raise NotFoundException("Store", username)

        products = await self._products.search(
            vendor_id=vendor.id,
            active_only=True,
            page=page,
            page_size=page_size,
            sort_by=sort_by,
            sort_dir=sort_dir,
        )
        return {"vendor": vendor, **products}

    async def create(
        self,
        payload: ProductCreateRequest,
        vendor_id: UUID,
    ) -> Product:
        if await self._categories.get_by_id(payload.category_id) is None:
            raise NotFoundException("Category", payload.category_id)

        sku = payload.sku.strip()
        if await self._products.sku_exists(sku):
            raise ConflictException(f"Product SKU '{sku}' already exists")

        self._validate_prices(payload.base_price, payload.sale_price)

        product = await self._products.create(
            vendor_id=vendor_id,
            category_id=payload.category_id,
            name=payload.name.strip(),
            slug=await _unique_slug(payload.name, self._products),
            description=payload.description,
            short_description=payload.short_description,
            base_price=payload.base_price,
            sale_price=payload.sale_price,
            sku=sku,
            weight_kg=payload.weight_kg,
            is_featured=payload.is_featured,
            attributes=payload.attributes,
            meta_title=payload.meta_title,
            meta_description=payload.meta_description,
        )
        await self._index_product(product)
        return product

    async def update(
        self,
        product_id: UUID,
        payload: ProductUpdateRequest,
        actor: User,
    ) -> Product:
        product = await self._products.get_with_details(
            product_id,
            active_only=False,
            include_reviews=False,
        )
        if product is None:
            raise NotFoundException("Product", product_id)
        self._authorize_owner(product, actor)

        values = payload.model_dump(exclude_unset=True)
        if not values:
            raise ValidationException("At least one product field must be provided")

        if "category_id" in values:
            if await self._categories.get_by_id(values["category_id"]) is None:
                raise NotFoundException("Category", values["category_id"])

        if "sku" in values:
            sku = values["sku"].strip()
            if await self._products.sku_exists(sku, exclude_id=product_id):
                raise ConflictException(f"Product SKU '{sku}' already exists")
            values["sku"] = sku

        if "name" in values:
            values["name"] = values["name"].strip()
            values["slug"] = await _unique_slug(
                values["name"],
                self._products,
                exclude_id=product_id,
            )

        base_price = values.get("base_price", product.base_price)
        sale_price = values.get("sale_price", product.sale_price)
        self._validate_prices(base_price, sale_price)
        effective_base = sale_price or base_price
        for variant in product.variants:
            if effective_base + variant.price_modifier < 0:
                raise ValidationException(
                    f"Updated price would make variant '{variant.name}' negative"
                )

        product = await self._products.update(product, values)
        await self._index_product(product)
        return product

    async def soft_delete(self, product_id: UUID, actor: User) -> None:
        product = await self._products.get_or_raise(product_id)
        self._authorize_owner(product, actor)
        await self._products.update(
            product,
            is_active=False,
            refresh=False,
        )
        await self._deindex_product(product_id)

    async def update_stock(
        self,
        variant_id: UUID,
        quantity_delta: int,
        *,
        performed_by: UUID | None = None,
        reference: str | None = None,
        notes: str | None = None,
    ) -> Inventory:
        """Backward-compatible entry point; stock is now keyed by variant_id."""
        return await self._inventory.adjust(
            variant_id,
            InventoryAdjustmentRequest(
                quantity=quantity_delta,
                transaction_type=InventoryTransactionType.MANUAL_ADJUSTMENT,
                reference=reference,
                notes=notes,
            ),
            performed_by=performed_by,
        )

    @staticmethod
    def _authorize_owner(product: Product, actor: User) -> None:
        role = actor_role(actor)
        if role == UserRole.VENDOR and product.vendor_id != actor_id(actor):
            raise ForbiddenException("You can only manage your own products")
        if role not in {
            UserRole.VENDOR,
            UserRole.ADMIN,
            UserRole.SUPER_ADMIN,
        }:
            raise ForbiddenException("You do not have permission to manage products")

    @staticmethod
    def _validate_prices(
        base_price: Decimal,
        sale_price: Decimal | None,
    ) -> None:
        if base_price <= 0:
            raise ValidationException("base_price must be greater than zero")
        if sale_price is not None:
            if sale_price <= 0:
                raise ValidationException("sale_price must be greater than zero")
            if sale_price >= base_price:
                raise ValidationException("sale_price must be less than base_price")

    async def _index_product(self, product: Product) -> None:
        from app.services.search_service import build_product_document, index_product

        try:
            detailed = await self._products.get_with_details(
                product.id,
                active_only=False,
                include_reviews=False,
            )
            if detailed is None:
                return
            if not await index_product(build_product_document(detailed)):
                logger.warning("Product %s was not indexed", product.id)
        except Exception:
            logger.exception("Unexpected product-indexing failure for %s", product.id)

    async def _deindex_product(self, product_id: UUID) -> None:
        from app.services.search_service import delete_product

        try:
            if not await delete_product(product_id):
                logger.warning("Product %s was not removed from search", product_id)
        except Exception:
            logger.exception("Unexpected product-deindexing failure for %s", product_id)
