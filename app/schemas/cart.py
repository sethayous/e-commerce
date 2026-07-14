from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class CartItemRequest(BaseModel):
    variant_id: UUID
    quantity: int = Field(
        ge=1,
        le=100,
    )


class CartItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    variant_id: UUID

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
