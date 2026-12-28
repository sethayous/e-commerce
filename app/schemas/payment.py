"""Payment request and response schemas."""

from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.models.enums.payment import PaymentProvider, PaymentStatus


class PaymentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    order_id: UUID
    provider: PaymentProvider
    provider_payment_id: str | None = None
    amount: Decimal
    currency: str
    status: PaymentStatus
    refunded_amount: Decimal
    gateway_data: dict | None = None
    created_at: datetime
    updated_at: datetime


class VendorQrInstruction(BaseModel):
    fulfillment_id: UUID
    vendor_id: UUID
    vendor_name: str
    vendor_username: str
    qr_url: str
    amount: Decimal
    currency: str = "USD"


class PaymentActionResponse(BaseModel):
    """Browser action required after a payment is initiated."""

    type: Literal[
        "none", "redirect", "form", "embedded", "paypal_card", "vendor_qr"
    ] = "none"
    url: str | None = None
    method: Literal["GET", "POST"] = "GET"
    fields: dict[str, str] | None = None
    client_secret: str | None = None
    client_token: str | None = None
    client_id: str | None = None
    vendor_qr_payments: list[VendorQrInstruction] | None = None


class PaymentInitiationResponse(BaseModel):
    payment: PaymentResponse
    action: PaymentActionResponse
