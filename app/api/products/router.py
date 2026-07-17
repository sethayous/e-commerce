"""Product, variant, image, and product-review endpoints."""

from __future__ import annotations

import uuid
from decimal import Decimal
from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.common import paginated_payload
from app.api.dependencies import RecommendationServiceDep
from app.api.contracts import (
    ProductImageUpdateRequest,
    ProductVariantCreateRequest,
    ProductVariantUpdateRequest,
)
from app.core.config.paths import PRODUCT_UPLOAD_DIR
from app.core.database.session import get_db
from app.core.exceptions.http import ValidationException
from app.core.security.dependencies import VendorUser
from app.schemas.common import PaginatedResponse
from app.schemas.product import (
    ProductCreateRequest,
    ProductDetailResponse,
    ProductImageResponse,
    ProductListItem,
    StorefrontResponse,
    ProductUpdateRequest,
    ProductVariantResponse,
)
from app.schemas.recommendation import RecommendationResponse
from app.services.product_image_service import ProductImageService
from app.services.product_service import ProductService
from app.services.product_variant_service import ProductVariantService

router = APIRouter(prefix="/products", tags=["Products"])
_ALLOWED_IMAGE_TYPES = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
}
_MAX_IMAGE_BYTES = 5 * 1024 * 1024


@router.get("", response_model=PaginatedResponse[ProductListItem])
async def list_products(
    q: str | None = Query(default=None, max_length=200),
    category_id: UUID | None = None,
    min_price: Decimal | None = Query(default=None, ge=0),
    max_price: Decimal | None = Query(default=None, ge=0),
    is_featured: bool | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    sort_by: str = Query(
        default="created_at",
        pattern="^(created_at|base_price|average_rating|view_count)$",
    ),
    sort_dir: str = Query(default="desc", pattern="^(asc|desc)$"),
    db: AsyncSession = Depends(get_db),
):
    if min_price is not None and max_price is not None and min_price > max_price:
        raise ValidationException("min_price cannot exceed max_price")
    result = await ProductService(db).search(
        query=q,
        category_id=category_id,
        min_price=min_price,
        max_price=max_price,
        is_featured=is_featured,
        active_only=True,
        page=page,
        page_size=page_size,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )
    return paginated_payload(result, ProductListItem)


@router.get("/slug/{slug}", response_model=ProductDetailResponse)
async def get_product(slug: str, db: AsyncSession = Depends(get_db)):
    return await ProductService(db).get_by_slug(slug, track_view=True)


@router.get("/store/{username}", response_model=StorefrontResponse)
async def get_storefront(
    username: str,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=24, ge=1, le=100),
    sort_by: str = Query(
        default="created_at",
        pattern="^(created_at|base_price|average_rating|view_count)$",
    ),
    sort_dir: str = Query(default="desc", pattern="^(asc|desc)$"),
    db: AsyncSession = Depends(get_db),
):
    return await ProductService(db).storefront(
        username,
        page=page,
        page_size=page_size,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )


@router.post(
    "", response_model=ProductDetailResponse, status_code=status.HTTP_201_CREATED
)
async def create_product(
    payload: ProductCreateRequest,
    current_user: VendorUser,
    db: AsyncSession = Depends(get_db),
):
    service = ProductService(db)
    product = await service.create(payload, vendor_id=current_user.id)
    return await service.get_by_id(product.id, active_only=False)


@router.patch("/{product_id}", response_model=ProductDetailResponse)
async def update_product(
    product_id: UUID,
    payload: ProductUpdateRequest,
    current_user: VendorUser,
    db: AsyncSession = Depends(get_db),
):
    return await ProductService(db).update(product_id, payload, actor=current_user)


@router.delete("/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_product(
    product_id: UUID, current_user: VendorUser, db: AsyncSession = Depends(get_db)
) -> None:
    await ProductService(db).soft_delete(product_id, actor=current_user)


@router.get("/{product_id}/variants", response_model=list[ProductVariantResponse])
async def list_variants(
    product_id: UUID,
    active_only: bool = Query(default=True),
    db: AsyncSession = Depends(get_db),
):
    return await ProductVariantService(db).list_for_product(
        product_id, active_only=active_only
    )


@router.post(
    "/{product_id}/variants",
    response_model=ProductVariantResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_variant(
    product_id: UUID,
    payload: ProductVariantCreateRequest,
    current_user: VendorUser,
    db: AsyncSession = Depends(get_db),
):
    return await ProductVariantService(db).create(
        product_id,
        actor=current_user,
        **payload.model_dump(),
    )


@router.patch("/variants/{variant_id}", response_model=ProductVariantResponse)
async def update_variant(
    variant_id: UUID,
    payload: ProductVariantUpdateRequest,
    current_user: VendorUser,
    db: AsyncSession = Depends(get_db),
):
    return await ProductVariantService(db).update(
        variant_id,
        actor=current_user,
        **payload.model_dump(exclude_unset=True),
    )


@router.delete("/variants/{variant_id}", response_model=ProductVariantResponse)
async def deactivate_variant(
    variant_id: UUID, current_user: VendorUser, db: AsyncSession = Depends(get_db)
):
    return await ProductVariantService(db).deactivate(variant_id, current_user)


@router.get("/{product_id}/images", response_model=list[ProductImageResponse])
async def list_images(product_id: UUID, db: AsyncSession = Depends(get_db)):
    return await ProductImageService(db).list_for_product(product_id)


@router.post(
    "/{product_id}/images/upload",
    response_model=ProductImageResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_image(
    product_id: UUID,
    current_user: VendorUser,
    file: UploadFile = File(...),
    alt_text: str | None = Form(default=None, max_length=255),
    is_primary: bool = Form(default=False),
    sort_order: int = Form(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    extension = _ALLOWED_IMAGE_TYPES.get(file.content_type or "")
    if extension is None:
        raise ValidationException("Only JPEG, PNG, and WebP images are supported")
    content = await file.read(_MAX_IMAGE_BYTES + 1)
    if len(content) > _MAX_IMAGE_BYTES:
        raise ValidationException("Product images cannot exceed 5 MB")
    upload_dir = Path(PRODUCT_UPLOAD_DIR)
    upload_dir.mkdir(parents=True, exist_ok=True)
    filename = f"{product_id}_{uuid.uuid4().hex}{extension}"
    destination = upload_dir / filename
    destination.write_bytes(content)
    try:
        return await ProductImageService(db).add(
            product_id,
            url=f"/static/products/{filename}",
            actor=current_user,
            alt_text=alt_text,
            sort_order=sort_order,
            is_primary=is_primary,
        )
    except Exception:
        destination.unlink(missing_ok=True)
        raise
    finally:
        await file.close()


@router.patch("/images/{image_id}", response_model=ProductImageResponse)
async def update_image(
    image_id: UUID,
    payload: ProductImageUpdateRequest,
    current_user: VendorUser,
    db: AsyncSession = Depends(get_db),
):
    return await ProductImageService(db).update(
        image_id,
        actor=current_user,
        **payload.model_dump(exclude_unset=True),
    )


@router.put("/images/{image_id}/primary", response_model=ProductImageResponse)
async def set_primary_image(
    image_id: UUID, current_user: VendorUser, db: AsyncSession = Depends(get_db)
):
    return await ProductImageService(db).set_primary(image_id, current_user)


@router.delete("/images/{image_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_image(
    image_id: UUID, current_user: VendorUser, db: AsyncSession = Depends(get_db)
) -> None:
    await ProductImageService(db).delete(image_id, current_user)


@router.get("/{product_id}/similar", response_model=RecommendationResponse)
async def similar_products(
    product_id: UUID,
    service: RecommendationServiceDep,
    limit: int = Query(default=10, ge=1, le=100),
):
    return await service.similar_products(
        product_id,
        limit=limit,
    )
