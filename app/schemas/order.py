from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums.order import OrderStatus
from app.models.enums.payment import PaymentProvider, PaymentStatus


class CheckoutRequest(BaseModel):
    shipping_address: dict[str, str]

    coupon_code: str | None = None
    notes: str | None = None

    payment_provider: PaymentProvider = PaymentProvider.STRIPE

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
    vendor_id: UUID
    fulfillment_id: UUID
    product_id: UUID
    variant_id: UUID | None = None
    variant_name: str | None = None
    product_name: str
    product_image_url: str | None = None
    sku: str
    quantity: int
    unit_price: Decimal
    total_price: Decimal


class OrderFulfillmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    vendor_id: UUID
    vendor_name: str
    vendor_username: str
    vendor_avatar_url: str | None = None
    aba_qr_url: str | None = None
    status: OrderStatus
    payment_status: PaymentStatus
    payment_submitted_at: datetime | None = None
    payment_confirmed_at: datetime | None = None
    subtotal: Decimal
    shipping_amount: Decimal
    total_amount: Decimal
    items: list[OrderItemResponse] = Field(default_factory=list)


class OrderResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    order_number: str
    status: OrderStatus

    subtotal: Decimal
    discount_amount: Decimal
    tax_amount: Decimal
    shipping_amount: Decimal
    total_amount: Decimal

    shipping_address: dict
    notes: str | None = None

    items: list[OrderItemResponse] = Field(default_factory=list)
    fulfillments: list[OrderFulfillmentResponse] = Field(default_factory=list)

    created_at: datetime
