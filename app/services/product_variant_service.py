"""Product-variant lifecycle service."""

from __future__ import annotations

from decimal import Decimal
from typing import Any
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
from app.models.catalog.product_variant import ProductVariant
from app.models.enums.user import UserRole
from app.repositories.product_repository import ProductRepository
from app.repositories.product_variant_repository import ProductVariantRepository
from app.services.common import actor_id, actor_role
from app.services.inventory_service import InventoryService


class ProductVariantService:
    """Create variants and their one-to-one inventory records atomically."""

    def __init__(self, db: AsyncSession) -> None:
        self._products = ProductRepository(db)
        self._variants = ProductVariantRepository(db)
        self._inventory = InventoryService(db)

    async def get(self, variant_id: UUID) -> ProductVariant:
        variant = await self._variants.get_with_inventory(variant_id)
        if variant is None:
            raise NotFoundException("ProductVariant", variant_id)
        return variant

    async def list_for_product(
        self,
        product_id: UUID,
        *,
        active_only: bool = False,
    ) -> list[ProductVariant]:
        if await self._products.get_by_id(product_id) is None:
            raise NotFoundException("Product", product_id)
        return await self._variants.list_for_product(
            product_id,
            active_only=active_only,
        )

    async def create(
        self,
        product_id: UUID,
        *,
        name: str,
        sku: str,
        actor: User,
        price_modifier: Decimal = Decimal("0.00"),
        attributes: dict[str, Any] | None = None,
        is_active: bool = True,
        initial_quantity: int = 0,
        reorder_point: int = 10,
        reorder_quantity: int = 50,
        warehouse_location: str | None = None,
    ) -> ProductVariant:
        product = await self._products.get_or_raise(product_id)
        self._authorize_owner(product, actor)

        normalized_sku = sku.strip()
        if await self._variants.sku_exists(normalized_sku):
            raise ConflictException(f"Variant SKU '{normalized_sku}' already exists")
        if not name.strip():
            raise ValidationException("Variant name cannot be empty")
        self._validate_effective_price(product, price_modifier)

        variant = await self._variants.create(
            product_id=product_id,
            name=name.strip(),
            sku=normalized_sku,
            price_modifier=price_modifier,
            attributes=attributes,
            is_active=is_active,
        )
        await self._inventory.create_for_variant(
            variant.id,
            initial_quantity=initial_quantity,
            reorder_point=reorder_point,
            reorder_quantity=reorder_quantity,
            warehouse_location=warehouse_location,
            performed_by=actor.id,
            reference=normalized_sku,
        )
        return await self.get(variant.id)

    async def update(
        self,
        variant_id: UUID,
        *,
        actor: User,
        name: str | None = None,
        sku: str | None = None,
        price_modifier: Decimal | None = None,
        attributes: dict[str, Any] | None = None,
        is_active: bool | None = None,
    ) -> ProductVariant:
        variant = await self.get(variant_id)
        self._authorize_owner(variant.product, actor)

        values: dict[str, Any] = {}
        if name is not None:
            if not name.strip():
                raise ValidationException("Variant name cannot be empty")
            values["name"] = name.strip()
        if sku is not None:
            normalized_sku = sku.strip()
            if await self._variants.sku_exists(
                normalized_sku,
                exclude_id=variant_id,
            ):
                raise ConflictException(
                    f"Variant SKU '{normalized_sku}' already exists"
                )
            values["sku"] = normalized_sku
        if price_modifier is not None:
            self._validate_effective_price(variant.product, price_modifier)
            values["price_modifier"] = price_modifier
        if attributes is not None:
            values["attributes"] = attributes
        if is_active is not None:
            values["is_active"] = is_active

        if not values:
            raise ValidationException("At least one variant field must be provided")
        return await self._variants.update(variant, values)

    async def deactivate(self, variant_id: UUID, actor: User) -> ProductVariant:
        variant = await self.get(variant_id)
        self._authorize_owner(variant.product, actor)
        return await self._variants.update(variant, is_active=False)

    @staticmethod
    def _validate_effective_price(
        product: Product,
        price_modifier: Decimal,
    ) -> None:
        product_price = product.sale_price or product.base_price
        if product_price + price_modifier < 0:
            raise ValidationException("Variant effective price cannot be negative")

    @staticmethod
    def effective_price(variant: ProductVariant) -> Decimal:
        product_price = variant.product.sale_price or variant.product.base_price
        price = product_price + variant.price_modifier
        if price < 0:
            raise ValidationException("Variant price cannot be negative")
        return price

    @staticmethod
    def _authorize_owner(product: Product, actor: User) -> None:
        role = actor_role(actor)
        if role == UserRole.VENDOR and product.vendor_id != actor_id(actor):
            raise ForbiddenException("You can only manage variants for your products")
        if role not in {
            UserRole.VENDOR,
            UserRole.ADMIN,
            UserRole.SUPER_ADMIN,
        }:
            raise ForbiddenException("You do not have permission to manage variants")
