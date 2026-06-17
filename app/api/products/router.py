"""Products API — list, detail, CRUD, image upload, views."""

from __future__ import annotations

import logging
import uuid as _uuid
from decimal import Decimal
from pathlib import Path
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config.paths import PRODUCT_UPLOAD_DIR
from app.core.config.settings import settings
from app.core.database.session import get_db
from app.core.exceptions.http import ValidationException
from app.core.security.dependencies import CurrentUser, VendorUser
from app.models.catalog.product import Product
from app.models.catalog.product_image import ProductImage
from app.models.enums.analytics import EventType
from app.repositories.product_repository import ProductRepository
from app.schemas.common import PaginatedResponse
from app.schemas.product import (ProductCreateRequest, ProductDetailResponse,
                                 ProductListItem, ProductUpdateRequest)
from app.schemas.recommendation import RecommendationResponse
from app.services.analytics_service import AnalyticsService
from app.services.product_service import ProductService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/products", tags=["Products"])


def _safe_detail(product: Product) -> ProductDetailResponse:
    """Build response without triggering lazy-load on unloaded relationships."""
    images = []
    try:
        for img in product.images or []:
            images.append(
                {
                    "id": str(img.id),
                    "url": img.url,
                    "alt_text": img.alt_text,
                    "is_primary": img.is_primary,
                    "sort_order": img.sort_order,
                }
            )
    except Exception:
        pass
    return ProductDetailResponse(
        id=product.id,
        name=product.name,
        slug=product.slug,
        description=product.description,
        short_description=product.short_description,
        base_price=product.base_price,
        sale_price=product.sale_price,
        sku=product.sku,
        average_rating=product.average_rating,
        review_count=product.review_count,
        view_count=product.view_count,
        attributes=product.attributes,
        images=images,
        variants=[],
        created_at=product.created_at,
    )


@router.get("/", response_model=PaginatedResponse, summary="List products")
async def list_products(
    q: Optional[str] = None,
    category_id: Optional[UUID] = None,
    min_price: Optional[Decimal] = None,
    max_price: Optional[Decimal] = None,
    is_featured: Optional[bool] = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    sort_by: str = Query(
        default="created_at",
        pattern="^(created_at|base_price|average_rating|view_count)$",
    ),
    sort_dir: str = Query(default="desc", pattern="^(asc|desc)$"),
    db: AsyncSession = Depends(get_db),
) -> PaginatedResponse:
    repo = ProductRepository(db)
    result = await repo.search(
        query=q,
        category_id=category_id,
        min_price=min_price,
        max_price=max_price,
        is_featured=is_featured,
        page=page,
        page_size=page_size,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )
    items = []
    for p in result["items"]:
        primary_image = None
        try:
            primary_image = next(
                (img.url for img in p.images if img.is_primary),
                next((img.url for img in p.images), None) if p.images else None,
            )
        except Exception:
            logger.exception(
                "Failed to resolve primary image for product %s",
                p.id,
            )
        items.append(
            ProductListItem(
                id=p.id,
                name=p.name,
                slug=p.slug,
                base_price=p.base_price,
                sale_price=p.sale_price,
                average_rating=p.average_rating,
                review_count=p.review_count,
                is_featured=p.is_featured,
                primary_image=primary_image,
            )
        )
    return PaginatedResponse(
        items=items,
        total=result["total"],
        page=result["page"],
        page_size=result["page_size"],
        pages=result["pages"],
    )





@router.post(
    "/",
    response_model=ProductDetailResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create product (Vendor)",
)
async def create_product(
    payload: ProductCreateRequest,
    current_user: VendorUser,
    db: AsyncSession = Depends(get_db),
) -> ProductDetailResponse:
    service = ProductService(db)
    product = await service.create(payload, vendor_id=current_user.id)
    return _safe_detail(product)


@router.patch(
    "/{product_id}",
    response_model=ProductDetailResponse,
    summary="Update product (Vendor)",
)
async def update_product(
    product_id: UUID,
    payload: ProductUpdateRequest,
    current_user: VendorUser,
    db: AsyncSession = Depends(get_db),
) -> ProductDetailResponse:
    service = ProductService(db)
    product = await service.update(product_id, payload, actor=current_user)
    result = await db.execute(
        select(Product)
        .where(Product.id == product_id)
        .options(selectinload(Product.images))
    )
    loaded = result.scalar_one_or_none() or product
    return _safe_detail(loaded)


@router.delete(
    "/{product_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Soft-delete product (Vendor)",
)
async def delete_product(
    product_id: UUID,
    current_user: VendorUser,
    db: AsyncSession = Depends(get_db),
) -> None:
    service = ProductService(db)
    await service.soft_delete(product_id, actor=current_user)


@router.post("/{product_id}/images/upload", summary="Upload product image (Vendor)")
async def upload_product_image(
    product_id: UUID,
    current_user: VendorUser,
    file: UploadFile = File(...),
    is_primary: bool = Form(default=True),
    db: AsyncSession = Depends(get_db),
) -> dict:
    if not file.content_type or not file.content_type.startswith("image/"):
        raise ValidationException("Only image files allowed (jpg, png, webp)")
    content = await file.read()
    if len(content) > 5 * 1024 * 1024:
        raise ValidationException("Image must be smaller than 5 MB")
    ext = (file.filename or "img.jpg").rsplit(".", 1)[-1].lower()
    if ext not in ("jpg", "jpeg", "png", "webp", "gif"):
        ext = "jpg"
    filename = f"{product_id}_{_uuid.uuid4().hex[:10]}.{ext}"
    path = PRODUCT_UPLOAD_DIR / filename
    path.write_bytes(content)
    print(path)
    print(path.exists())
    image_url = f"{settings.BACKEND_URL}/static/products/{filename}"

    if is_primary:
        await db.execute(
            update(ProductImage)
            .where(ProductImage.product_id == product_id)
            .values(is_primary=False)
        )
    img = ProductImage(
        product_id=product_id,
        url=image_url,
        alt_text=file.filename or "Product image",
        is_primary=is_primary,
        sort_order=0,
    )
    print(PRODUCT_UPLOAD_DIR.resolve())
    print((PRODUCT_UPLOAD_DIR / filename).exists())
    db.add(img)
    await db.flush()
    return {"id": str(img.id), "url": image_url, "is_primary": is_primary}

@router.get(
    "/{slug}", response_model=ProductDetailResponse, summary="Product detail by slug"
)
async def get_product(
    slug: str,
    db: AsyncSession = Depends(get_db),
) -> ProductDetailResponse:
    service = ProductService(db)
    product = await service.get_by_slug(slug)
    # Eagerly reload with images to avoid lazy-load
    result = await db.execute(
        select(Product)
        .where(Product.id == product.id)
        .options(selectinload(Product.images))
    )
    loaded = result.scalar_one_or_none() or product
    return _safe_detail(loaded)

@router.get(
    "/{product_id}/similar",
    response_model=RecommendationResponse,
    summary="Similar products",
)
async def similar_products(
    product_id: UUID,
    limit: int = Query(default=8, ge=1, le=20),
    db: AsyncSession = Depends(get_db),
) -> RecommendationResponse:
    from app.ml.recommenders.engine import RecommendationEngine

    engine = RecommendationEngine(db)
    recs = await engine.get_similar_products(product_id, limit=limit)
    return RecommendationResponse(recommendations=recs, count=len(recs))


@router.post("/{product_id}/views", status_code=status.HTTP_204_NO_CONTENT)
async def track_view(
    product_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> None:
    try:
        await AnalyticsService(db).track_event(
            event_type=EventType.VIEW, product_id=product_id
        )
    except Exception:
        pass


@router.get("/{product_id}/reviews", summary="List product reviews")
async def list_reviews(
    product_id: UUID,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
) -> dict:
    from app.services.review_service import ReviewService

    service = ReviewService(db)
    result = await service.list_reviews(product_id, page=page, page_size=page_size)
    return result


@router.post(
    "/{product_id}/reviews",
    status_code=status.HTTP_201_CREATED,
    summary="Submit a review",
)
async def create_review(
    product_id: UUID,
    current_user: CurrentUser,
    rating: int = Query(ge=1, le=5),
    title: Optional[str] = None,
    body: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
) -> dict:
    from app.services.review_service import ReviewService

    service = ReviewService(db)
    review = await service.submit_review(
        user_id=current_user.id,
        product_id=product_id,
        rating=rating,
        title=title,
        body=body,
    )
    return {
        "id": str(review.id),
        "rating": review.rating,
        "title": review.title,
        "body": review.body,
        "is_verified_purchase": review.is_verified_purchase,
    }
