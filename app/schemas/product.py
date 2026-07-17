from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, computed_field, model_validator


class ProductImageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    url: str
    alt_text: str | None = None
    is_primary: bool
    sort_order: int


class VariantInventoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    quantity_on_hand: int
    quantity_reserved: int
    reorder_point: int
    reorder_quantity: int
    warehouse_location: str | None = None


class ProductVariantResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    sku: str
    price_modifier: Decimal
    attributes: dict | None = None
    is_active: bool
    inventory: VariantInventoryResponse | None = None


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

    images: list[ProductImageResponse] = Field(
        default_factory=list,
        exclude=True,
    )

    @computed_field  # type: ignore[prop-decorator]
    @property
    def primary_image(self) -> str | None:
        return next(
            (image.url for image in self.images if image.is_primary),
            None,
        )


class StoreVendorResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    username: str
    full_name: str
    avatar_url: str | None = None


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
    vendor: StoreVendorResponse

    created_at: datetime


class ProductCreateRequest(BaseModel):
    category_id: UUID
    name: str = Field(min_length=3, max_length=255)
    description: str | None = None
    short_description: str | None = Field(
        default=None,
        max_length=500,
    )
    base_price: Decimal = Field(
        gt=0,
        max_digits=12,
        decimal_places=2,
    )
    sale_price: Decimal | None = Field(
        default=None,
        gt=0,
        max_digits=12,
        decimal_places=2,
    )
    sku: str = Field(min_length=3, max_length=100)
    weight_kg: Decimal | None = Field(
        default=None,
        gt=0,
        max_digits=8,
        decimal_places=3,
    )
    is_featured: bool = False
    attributes: dict | None = None
    meta_title: str | None = Field(
        default=None,
        max_length=255,
    )
    meta_description: str | None = Field(
        default=None,
        max_length=500,
    )

    @model_validator(mode="after")
    def validate_sale_price(self):
        if self.sale_price is not None and self.sale_price >= self.base_price:
            raise ValueError("sale_price must be less than base_price")
        return self


class ProductUpdateRequest(BaseModel):
    category_id: UUID | None = None
    name: str | None = Field(default=None, min_length=3, max_length=255)
    description: str | None = None
    short_description: str | None = Field(default=None, max_length=500)

    base_price: Decimal | None = Field(
        default=None,
        gt=0,
        max_digits=12,
        decimal_places=2,
    )
    sale_price: Decimal | None = Field(
        default=None,
        gt=0,
        max_digits=12,
        decimal_places=2,
    )

    sku: str | None = Field(default=None, min_length=3, max_length=100)
    weight_kg: Decimal | None = Field(
        default=None,
        gt=0,
        max_digits=8,
        decimal_places=3,
    )

    is_active: bool | None = None
    is_featured: bool | None = None
    attributes: dict | None = None
    meta_title: str | None = Field(default=None, max_length=255)
    meta_description: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def validate_sale_price(self):
        if (
            self.base_price is not None
            and self.sale_price is not None
            and self.sale_price >= self.base_price
        ):
            raise ValueError("sale_price must be less than base_price")

        return self


class StorefrontResponse(BaseModel):
    vendor: StoreVendorResponse
    items: list[ProductListItem]
    total: int
    page: int
    page_size: int
    pages: int
