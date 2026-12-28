import re
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums.order import OrderStatus
from app.models.enums.payment import PaymentProvider, PaymentStatus

_IDEMPOTENCY_KEY_PATTERN = re.compile(r"^[A-Za-z0-9._:-]+$")
_REQUIRED_ADDRESS_FIELDS = {
    "full_name": 255,
    "address_line1": 255,
    "city": 100,
    "country": 100,
    "postal_code": 20,
}
_OPTIONAL_ADDRESS_FIELDS = {
    "address_line2": 255,
    "state": 100,
    "phone": 30,
}


class CheckoutRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    shipping_address: dict[str, str]

    coupon_code: str | None = Field(default=None, max_length=50)
    notes: str | None = Field(default=None, max_length=1000)

    payment_provider: PaymentProvider = PaymentProvider.STRIPE
    idempotency_key: str | None = Field(default=None, max_length=128)

    @field_validator("shipping_address")
    @classmethod
    def validate_address(cls, value: dict[str, str]) -> dict[str, str]:
        allowed = set(_REQUIRED_ADDRESS_FIELDS) | set(_OPTIONAL_ADDRESS_FIELDS)
        unknown = set(value) - allowed

        if unknown:
            raise ValueError(f"Unsupported address fields: {sorted(unknown)}")

        missing = set(_REQUIRED_ADDRESS_FIELDS) - set(value)
        if missing:
            raise ValueError(f"Missing address fields: {sorted(missing)}")

        normalized: dict[str, str] = {}
        for key, raw in value.items():
            text = raw.strip()
            max_length = (
                _REQUIRED_ADDRESS_FIELDS.get(key)
                or _OPTIONAL_ADDRESS_FIELDS[key]
            )
            if key in _REQUIRED_ADDRESS_FIELDS and not text:
                raise ValueError(f"Address field '{key}' cannot be empty")
            if key in _OPTIONAL_ADDRESS_FIELDS and not text:
                continue
            if len(text) > max_length:
                raise ValueError(
                    f"Address field '{key}' cannot exceed {max_length} characters"
                )
            normalized[key] = text
        return normalized

    @field_validator("coupon_code")
    @classmethod
    def normalize_coupon_code(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        return normalized or None

    @field_validator("notes")
    @classmethod
    def normalize_notes(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        return normalized or None

    @field_validator("idempotency_key")
    @classmethod
    def normalize_idempotency_key(cls, value: str | None) -> str | None:
        return normalize_idempotency_key(value)


def normalize_idempotency_key(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = value.strip()
    if not normalized:
        return None
    if len(normalized) > 128 or not _IDEMPOTENCY_KEY_PATTERN.fullmatch(normalized):
        raise ValueError(
            "idempotency_key must be 1-128 characters using letters, numbers, '.', '_', ':' or '-'"
        )
    return normalized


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
