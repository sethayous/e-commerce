"""Shopping-cart request and response schemas."""

from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, computed_field, model_validator


class CartItemRequest(BaseModel):
    """Add a product variant to the authenticated user's cart."""

    variant_id: UUID
    quantity: int = Field(ge=1, le=100)


class CartProductImageResponse(BaseModel):
    """Minimal image data used to choose the cart thumbnail."""

    model_config = ConfigDict(from_attributes=True)

    url: str
    alt_text: str | None = None
    sort_order: int = 0
    is_primary: bool = False


class CartProductSummary(BaseModel):
    """Small product projection embedded in each cart line."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    slug: str

    # Loaded from Product.images for the computed thumbnail, but intentionally
    # excluded from the API payload so cart responses stay compact.
    images: list[CartProductImageResponse] = Field(
        default_factory=list,
        exclude=True,
    )

    @computed_field(return_type=str | None)
    @property
    def primary_image(self) -> str | None:
        """Return the primary image, or the first ordered image as fallback."""

        if not self.images:
            return None

        primary_images = [image for image in self.images if image.is_primary]
        selected = min(
            primary_images or self.images,
            key=lambda image: image.sort_order,
        )
        return selected.url


class CartVariantSummary(BaseModel):
    """Variant and parent-product information required by cart UIs."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    sku: str
    product: CartProductSummary


class CartItemResponse(BaseModel):
    """A cart line with enough catalog data to render without extra requests."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    variant_id: UUID
    variant: CartVariantSummary

    quantity: int = Field(ge=1)
    unit_price: Decimal = Field(
        ge=0,
        max_digits=12,
        decimal_places=2,
    )

    total_price: Decimal = Decimal("0.00")

    @model_validator(mode="after")
    def calculate_total(self) -> "CartItemResponse":
        self.total_price = self.unit_price * self.quantity
        return self


class CartResponse(BaseModel):
    """Authenticated user's current shopping cart."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    items: list[CartItemResponse] = Field(default_factory=list)

    subtotal: Decimal = Decimal("0.00")
    coupon_id: UUID | None = None

    @model_validator(mode="after")
    def calculate_subtotal(self) -> "CartResponse":
        self.subtotal = sum(
            (item.total_price for item in self.items),
            start=Decimal("0.00"),
        )
        return self
