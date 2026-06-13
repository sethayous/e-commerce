from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class CheckoutRequest(BaseModel):
    shipping_address: dict[str, str]

    coupon_code: str | None = None
    notes: str | None = None

    payment_provider: str = "stripe"

    @field_validator("shipping_address")
    @classmethod
    def validate_address(cls, value):
        required = {
            "full_name",
            "address_line1",
            "city",
            "country",
            "postal_code",
        }

        missing = required - set(value.keys())

        if missing:
            raise ValueError(f"Missing address fields: {missing}")

        return value


class OrderItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    product_id: UUID
    product_name: str
    sku: str
    quantity: int
    unit_price: Decimal
    total_price: Decimal


class OrderResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    order_number: str
    status: str

    subtotal: Decimal
    discount_amount: Decimal
    tax_amount: Decimal
    shipping_amount: Decimal
    total_amount: Decimal

    shipping_address: dict
    notes: str | None = None

    items: list[OrderItemResponse] = Field(default_factory=list)

    created_at: datetime
