"""Saved payment method request and response schemas."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class PaymentMethodBillingAddress(BaseModel):
    line1: str | None = Field(default=None, max_length=255)
    line2: str | None = Field(default=None, max_length=255)
    city: str | None = Field(default=None, max_length=100)
    state: str | None = Field(default=None, max_length=100)
    postal_code: str | None = Field(default=None, max_length=20)
    country: str | None = Field(default=None, min_length=2, max_length=2)


class PaymentMethodSetupResponse(BaseModel):
    client_secret: str


class PaymentMethodSyncRequest(BaseModel):
    setup_intent_id: str = Field(min_length=3, max_length=255)
    label: str = Field(default="Payment card", min_length=1, max_length=50)
    is_default: bool = False


class SavedPaymentMethodUpdateRequest(BaseModel):
    label: str | None = Field(default=None, min_length=1, max_length=50)
    cardholder_name: str | None = Field(default=None, max_length=255)
    billing_address: PaymentMethodBillingAddress | None = None

    @model_validator(mode="after")
    def require_change(self) -> "SavedPaymentMethodUpdateRequest":
        if not self.model_fields_set:
            raise ValueError("At least one payment method field must be provided")
        return self


class SavedPaymentMethodResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    provider: str
    label: str
    card_brand: str
    card_last4: str
    exp_month: int
    exp_year: int
    cardholder_name: str | None = None
    billing_address: dict | None = None
    is_default: bool
    created_at: datetime
    updated_at: datetime
