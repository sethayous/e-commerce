from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class CartItemRequest(BaseModel):
    product_id: UUID
    variant_id: UUID | None = None
    quantity: int = Field(
        ge=1,
        le=100,
    )


class CartItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    product_id: UUID
    variant_id: UUID | None = None

    quantity: int
    unit_price: Decimal

    total_price: Decimal = Decimal("0.00")

    @model_validator(mode="after")
    def calculate_total(self):
        self.total_price = self.unit_price * self.quantity
        return self


class CartResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    items: list[CartItemResponse] = Field(default_factory=list)

    subtotal: Decimal = Decimal("0.00")
    coupon_code: str | None = None
