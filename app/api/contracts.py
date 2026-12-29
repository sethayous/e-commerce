"""Action-specific API request and response contracts.

Domain entity contracts remain in ``app.schemas``. These models describe
commands and dashboard projections that do not map one-to-one to ORM tables.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    field_validator,
    model_validator,
)

from app.core.security.password_policy import validate_password_strength
from app.models.enums.order import OrderStatus
from app.models.enums.payment import PaymentProvider, PaymentStatus
from app.schemas.chatbot import (
    MAX_CHATBOT_MESSAGE_LENGTH,
    normalize_chat_content,
    normalize_chat_metadata,
)
from app.schemas.order import normalize_idempotency_key
from app.schemas.review import (
    MAX_REVIEW_BODY_LENGTH,
    MAX_REVIEW_TITLE_LENGTH,
    normalize_review_body,
    normalize_review_title,
)


class ProfileUpdateRequest(BaseModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=255)
    phone: str | None = Field(default=None, max_length=30)
    avatar_url: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def require_change(self):
        if not self.model_fields_set:
            raise ValueError("At least one profile field must be provided")
        return self


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)

    @field_validator("new_password")
    @classmethod
    def validate_new_password(cls, value: str) -> str:
        return validate_password_strength(value)


class CartQuantityRequest(BaseModel):
    quantity: int = Field(ge=1, le=100)


class CouponCodeRequest(BaseModel):
    code: str = Field(min_length=1, max_length=50)


class ProductVariantCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    sku: str = Field(min_length=1, max_length=100)
    price_modifier: Decimal = Field(
        default=Decimal("0.00"), max_digits=12, decimal_places=2
    )
    attributes: dict[str, Any] | None = None
    is_active: bool = True
    initial_quantity: int = Field(default=0, ge=0)
    reorder_point: int = Field(default=10, ge=0)
    reorder_quantity: int = Field(default=50, ge=0)
    warehouse_location: str | None = Field(default=None, max_length=100)


class ProductVariantUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    sku: str | None = Field(default=None, min_length=1, max_length=100)
    price_modifier: Decimal | None = Field(
        default=None, max_digits=12, decimal_places=2
    )
    attributes: dict[str, Any] | None = None
    is_active: bool | None = None

    @model_validator(mode="after")
    def require_change(self):
        if not self.model_fields_set:
            raise ValueError("At least one variant field must be provided")
        return self


class ProductImageUpdateRequest(BaseModel):
    url: str | None = Field(default=None, max_length=500)
    alt_text: str | None = Field(default=None, max_length=255)
    sort_order: int | None = Field(default=None, ge=0)
    is_primary: bool | None = None

    @model_validator(mode="after")
    def require_change(self):
        if not self.model_fields_set:
            raise ValueError("At least one image field must be provided")
        return self


class InventoryCreateRequest(BaseModel):
    initial_quantity: int = Field(default=0, ge=0)
    reorder_point: int = Field(default=10, ge=0)
    reorder_quantity: int = Field(default=50, ge=0)
    warehouse_location: str | None = Field(default=None, max_length=100)
    reference: str | None = Field(default=None, max_length=100)


class PaymentProcessRequest(BaseModel):
    order_id: UUID
    provider: PaymentProvider
    payment_method_token: str | None = Field(default=None, max_length=500)


class PaymentCompletionRequest(BaseModel):
    order_id: UUID
    provider: PaymentProvider
    provider_payment_id: str | None = Field(default=None, max_length=500)


class RefundPaymentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    amount: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)
    currency: str | None = Field(
        default=None, min_length=3, max_length=3, pattern=r"^[A-Za-z]{3}$"
    )
    idempotency_key: str | None = Field(default=None, max_length=128)

    @field_validator("idempotency_key")
    @classmethod
    def validate_idempotency_key(cls, value: str | None) -> str | None:
        return normalize_idempotency_key(value)


class AbaPaymentSubmissionResponse(BaseModel):
    order_id: UUID
    submitted_at: datetime
    fulfillment_count: int


class OrderStatusRequest(BaseModel):
    status: OrderStatus


class VendorOrderStatusUpdateResponse(BaseModel):
    id: UUID
    fulfillment_id: UUID
    status: OrderStatus
    payment_status: PaymentStatus


class ReviewSubmissionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rating: int = Field(ge=1, le=5)
    title: str | None = Field(default=None, max_length=MAX_REVIEW_TITLE_LENGTH)
    body: str | None = Field(default=None, max_length=MAX_REVIEW_BODY_LENGTH)

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str | None) -> str | None:
        return normalize_review_title(value)

    @field_validator("body")
    @classmethod
    def validate_body(cls, value: str | None) -> str | None:
        return normalize_review_body(value)


class ReviewModerationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approved: bool


class ChatMessageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["user"] = "user"
    content: str = Field(min_length=1, max_length=MAX_CHATBOT_MESSAGE_LENGTH)
    metadata: dict[str, Any] | None = None

    @field_validator("content")
    @classmethod
    def validate_content(cls, value: str) -> str:
        return normalize_chat_content(value)

    @field_validator("metadata")
    @classmethod
    def validate_metadata(
        cls, value: dict[str, Any] | None
    ) -> dict[str, Any] | None:
        return normalize_chat_metadata(value)


class ResolveConversationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    satisfaction_rating: int | None = Field(default=None, ge=1, le=5)


class CreateVendorRequest(BaseModel):
    email: EmailStr
    username: str = Field(min_length=3, max_length=30, pattern=r"^[a-zA-Z0-9_]+$")
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=2, max_length=255)
    phone: str | None = Field(default=None, max_length=30)

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: str) -> str:
        return validate_password_strength(value)


class VendorStatusRequest(BaseModel):
    is_active: bool


class PlatformMetricsResponse(BaseModel):
    vendors: int
    customers: int
    products: int
    revenue_30d: Decimal
    orders_30d: int


class StoreSummaryResponse(BaseModel):
    vendor_id: UUID
    vendor_name: str
    vendor_email: EmailStr
    product_count: int
    order_count: int
    revenue: Decimal


class DailyRevenuePoint(BaseModel):
    date: date
    orders: int
    revenue: Decimal


class TopProductPoint(BaseModel):
    product_id: UUID
    name: str
    units_sold: int
    revenue: Decimal


class StoreVendorSummary(BaseModel):
    id: UUID
    name: str
    email: EmailStr
    is_active: bool


class StoreDetailResponse(BaseModel):
    vendor: StoreVendorSummary
    period_days: int
    daily_revenue: list[DailyRevenuePoint]
    top_products: list[TopProductPoint]


class VendorRevenueSummary(BaseModel):
    today: Decimal
    this_month: Decimal


class VendorOrderSummary(BaseModel):
    total: int
    completed: int
    ongoing: int
    pending: int


class VendorProductSummary(BaseModel):
    total: int
    low_stock: int


class VendorStoreProfileResponse(BaseModel):
    id: UUID
    username: str
    full_name: str
    avatar_url: str | None = None
    aba_qr_url: str | None = None


class VendorPaymentConfirmationResponse(BaseModel):
    order_id: UUID
    fulfillment_id: UUID
    status: OrderStatus
    payment_status: PaymentStatus


class VendorDashboardResponse(BaseModel):
    revenue: VendorRevenueSummary
    orders: VendorOrderSummary
    products: VendorProductSummary


class DailyRevenueResponse(BaseModel):
    date: date
    orders: int
    revenue: Decimal


class MonthlyRevenueResponse(BaseModel):
    month: str
    orders: int
    revenue: Decimal


class VendorOrderItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    product_id: UUID
    variant_id: UUID | None = None
    product_name: str
    variant_name: str | None = None
    sku: str
    quantity: int
    unit_price: Decimal
    total_price: Decimal


class VendorOrderResponse(BaseModel):
    id: UUID
    fulfillment_id: UUID
    order_number: str
    status: OrderStatus
    payment_status: PaymentStatus
    payment_provider: PaymentProvider | None = None
    payment_submitted_at: datetime | None = None
    vendor_total: Decimal
    total_amount: Decimal
    shipping_address: dict[str, Any]
    created_at: datetime
    items: list[VendorOrderItemResponse]


class VendorProductResponse(BaseModel):
    id: UUID
    name: str
    slug: str
    sku: str
    base_price: Decimal
    sale_price: Decimal | None = None
    is_active: bool
    is_featured: bool
    quantity_on_hand: int
    quantity_reserved: int
    quantity_available: int
    stock: int
    average_rating: Decimal
    review_count: int
    view_count: int


class VendorProductDetailResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    vendor_id: UUID
    category_id: UUID
    name: str
    slug: str
    description: str | None = None
    short_description: str | None = None
    base_price: Decimal
    sale_price: Decimal | None = None
    sku: str
    weight_kg: Decimal | None = None
    is_active: bool
    is_featured: bool
    meta_title: str | None = None
    meta_description: str | None = None
    attributes: dict[str, Any] | None = None
    average_rating: Decimal
    review_count: int
    view_count: int
    created_at: datetime
    updated_at: datetime
