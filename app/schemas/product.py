from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ProductImageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    url: str
    alt_text: str | None = None
    is_primary: bool
    sort_order: int


class ProductVariantResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    sku: str
    price_modifier: Decimal
    attributes: dict | None = None
    stock_quantity: int
    is_active: bool


class ProductListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    slug: str
    base_price: Decimal
    sale_price: Decimal | None = None
    average_rating: Decimal
    review_count: int
    is_featured: bool
    primary_image: str | None = None


class ProductDetailResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    slug: str
    description: str | None = None
    short_description: str | None = None
    base_price: Decimal
    sale_price: Decimal | None = None
    sku: str
    average_rating: Decimal
    review_count: int
    view_count: int
    attributes: dict | None = None

    images: list[ProductImageResponse] = Field(default_factory=list)
    variants: list[ProductVariantResponse] = Field(default_factory=list)

    created_at: datetime


class ProductCreateRequest(BaseModel):
    category_id: UUID
    name: str = Field(min_length=3, max_length=255)
    description: str | None = None
    short_description: str | None = Field(
        default=None,
        max_length=500,
    )
    base_price: Decimal = Field(gt=0)
    sale_price: Decimal | None = Field(
        default=None,
        gt=0,
    )
    sku: str = Field(min_length=3, max_length=100)
    weight_kg: Decimal | None = Field(
        default=None,
        gt=0,
    )

    is_featured: bool = False
    attributes: dict | None = None
    meta_title: str | None = None
    meta_description: str | None = None

    @model_validator(mode="after")
    def validate_sale_price(self):
        if self.sale_price is not None and self.sale_price >= self.base_price:
            raise ValueError("sale_price must be less than base_price")
        return self


class ProductUpdateRequest(BaseModel):
    name: str | None = None
    description: str | None = None

    base_price: Decimal | None = Field(
        default=None,
        gt=0,
    )

    sale_price: Decimal | None = None

    is_active: bool | None = None
    is_featured: bool | None = None

    attributes: dict | None = None
