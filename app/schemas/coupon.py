"""Coupon request and response schemas."""

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class CouponDiscountType(StrEnum):
    PERCENTAGE = "percentage"
    FIXED = "fixed"


class CouponCreateRequest(BaseModel):
    code: str = Field(min_length=1, max_length=50)
    description: str | None = Field(default=None, max_length=255)
    discount_type: CouponDiscountType
    discount_value: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    minimum_order_amount: Decimal = Field(
        default=Decimal("0.00"),
        ge=0,
        max_digits=12,
        decimal_places=2,
    )
    max_uses: int | None = Field(default=None, gt=0)
    usage_limit_per_user: int | None = Field(default=None, gt=0)
    is_active: bool = True
    starts_at: datetime | None = None
    expires_at: datetime | None = None

    @model_validator(mode="after")
    def validate_coupon(self) -> "CouponCreateRequest":
        if (
            self.discount_type == CouponDiscountType.PERCENTAGE
            and self.discount_value > 100
        ):
            raise ValueError("Percentage discount_value cannot exceed 100")
        if (
            self.starts_at is not None
            and self.expires_at is not None
            and self.starts_at >= self.expires_at
        ):
            raise ValueError("starts_at must be earlier than expires_at")
        return self


class CouponUpdateRequest(BaseModel):
    code: str | None = Field(default=None, min_length=1, max_length=50)
    description: str | None = Field(default=None, max_length=255)
    discount_type: CouponDiscountType | None = None
    discount_value: Decimal | None = Field(
        default=None,
        gt=0,
        max_digits=12,
        decimal_places=2,
    )
    minimum_order_amount: Decimal | None = Field(
        default=None,
        ge=0,
        max_digits=12,
        decimal_places=2,
    )
    max_uses: int | None = Field(default=None, gt=0)
    usage_limit_per_user: int | None = Field(default=None, gt=0)
    is_active: bool | None = None
    starts_at: datetime | None = None
    expires_at: datetime | None = None

    @model_validator(mode="after")
    def validate_update(self) -> "CouponUpdateRequest":
        if not self.model_fields_set:
            raise ValueError("At least one coupon field must be provided")
        if (
            self.discount_type == CouponDiscountType.PERCENTAGE
            and self.discount_value is not None
            and self.discount_value > 100
        ):
            raise ValueError("Percentage discount_value cannot exceed 100")
        if (
            self.starts_at is not None
            and self.expires_at is not None
            and self.starts_at >= self.expires_at
        ):
            raise ValueError("starts_at must be earlier than expires_at")
        return self


class CouponResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    code: str
    description: str | None = None
    discount_type: CouponDiscountType
    discount_value: Decimal
    minimum_order_amount: Decimal
    max_uses: int | None = None
    current_uses: int
    is_active: bool
    starts_at: datetime | None = None
    expires_at: datetime | None = None
    usage_limit_per_user: int | None = None
    created_by: UUID | None = None
    updated_by: UUID | None = None
    created_at: datetime
    updated_at: datetime


class CouponPublicResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    code: str
    description: str | None = None
    discount_type: CouponDiscountType
    discount_value: Decimal
    minimum_order_amount: Decimal
    max_uses: int | None = None
    current_uses: int
    starts_at: datetime | None = None
    expires_at: datetime | None = None
