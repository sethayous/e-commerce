"""Product-image service."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions.http import (
    ForbiddenException,
    NotFoundException,
    ValidationException,
)
from app.models.auth.user import User
from app.models.catalog.product import Product
from app.models.catalog.product_image import ProductImage
from app.models.enums.user import UserRole
from app.repositories.product_image_repository import ProductImageRepository
from app.repositories.product_repository import ProductRepository
from app.services.common import actor_id, actor_role


class ProductImageService:
    """Manage product-image metadata while storage remains an adapter concern."""

    def __init__(self, db: AsyncSession) -> None:
        self._products = ProductRepository(db)
        self._images = ProductImageRepository(db)

    async def list_for_product(self, product_id: UUID) -> list[ProductImage]:
        if await self._products.get_by_id(product_id) is None:
            raise NotFoundException("Product", product_id)
        return await self._images.list_for_product(product_id)

    async def add(
        self,
        product_id: UUID,
        *,
        url: str,
        actor: User,
        alt_text: str | None = None,
        sort_order: int = 0,
        is_primary: bool = False,
    ) -> ProductImage:
        product = await self._products.get_or_raise(product_id)
        self._authorize_owner(product, actor)

        normalized_url = url.strip()
        if not normalized_url:
            raise ValidationException("Image URL cannot be empty")

        existing = await self._images.list_for_product(product_id)
        make_primary = is_primary or not existing
        if make_primary:
            await self._images.clear_primary(product_id)

        return await self._images.create(
            product_id=product_id,
            url=normalized_url,
            alt_text=alt_text.strip() if alt_text else None,
            sort_order=sort_order,
            is_primary=make_primary,
        )

    async def update(
        self,
        image_id: UUID,
        *,
        actor: User,
        url: str | None = None,
        alt_text: str | None = None,
        sort_order: int | None = None,
        is_primary: bool | None = None,
    ) -> ProductImage:
        image = await self._images.get_by_id(image_id)
        if image is None:
            raise NotFoundException("ProductImage", image_id)
        product = await self._products.get_or_raise(image.product_id)
        self._authorize_owner(product, actor)

        values: dict[str, object] = {}
        if url is not None:
            normalized_url = url.strip()
            if not normalized_url:
                raise ValidationException("Image URL cannot be empty")
            values["url"] = normalized_url
        if alt_text is not None:
            values["alt_text"] = alt_text.strip() or None
        if sort_order is not None:
            values["sort_order"] = sort_order
        if is_primary is not None:
            if not is_primary and image.is_primary:
                raise ValidationException(
                    "Set another image as primary before unsetting the current primary image"
                )
            values["is_primary"] = is_primary
            if is_primary:
                await self._images.clear_primary(
                    image.product_id,
                    exclude_image_id=image.id,
                )

        if not values:
            raise ValidationException("At least one image field must be provided")
        return await self._images.update(image, values)

    async def set_primary(self, image_id: UUID, actor: User) -> ProductImage:
        return await self.update(image_id, actor=actor, is_primary=True)

    async def delete(self, image_id: UUID, actor: User) -> None:
        image = await self._images.get_by_id(image_id)
        if image is None:
            raise NotFoundException("ProductImage", image_id)
        product = await self._products.get_or_raise(image.product_id)
        self._authorize_owner(product, actor)

        product_id = image.product_id
        was_primary = image.is_primary
        await self._images.delete(image)

        if was_primary:
            remaining = await self._images.list_for_product(product_id)
            if remaining:
                await self._images.update(remaining[0], is_primary=True)

    @staticmethod
    def _authorize_owner(product: Product, actor: User) -> None:
        role = actor_role(actor)
        if role == UserRole.VENDOR and product.vendor_id != actor_id(actor):
            raise ForbiddenException("You can only manage images for your products")
        if role not in {
            UserRole.VENDOR,
            UserRole.ADMIN,
            UserRole.SUPER_ADMIN,
        }:
            raise ForbiddenException("You do not have permission to manage images")
