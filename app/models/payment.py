from __future__ import annotations

import uuid
from decimal import Decimal
from enum import StrEnum
from typing import Optional

from sqlalchemy import UUID, ForeignKey, Numeric, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database.session import Base
from app.models.base import TimestampMixin
from app.models.order import Order

# ═════════════════════════════════════════════════════════════════════════════
# PAYMENTS
# ═════════════════════════════════════════════════════════════════════════════


class PaymentStatus(StrEnum):
    PENDING = "pending"
    PROCESSING = "processing"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    REFUNDED = "refunded"
    PARTIALLY_REFUNDED = "partially_refunded"


class PaymentProvider(StrEnum):
    STRIPE = "stripe"
    PAYPAL = "paypal"
    ABA_PAYWAY = "aba_payway"
    KHQR = "khqr"
    COD = "cod"


class Payment(TimestampMixin, Base):
    __tablename__ = "payments"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("orders.id", ondelete="RESTRICT"), unique=True, nullable=False
    )
    provider: Mapped[PaymentProvider] = mapped_column(String(30), nullable=False)
    provider_payment_id: Mapped[Optional[str]] = mapped_column(
        String(255), index=True
    )  # Stripe charge ID etc.
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), default="USD", nullable=False)
    status: Mapped[PaymentStatus] = mapped_column(
        String(30), default=PaymentStatus.PENDING
    )
    refunded_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("0.00")
    )
    gateway_data: Mapped[Optional[dict]] = mapped_column(
        "metadata", JSONB
    )  # gateway-specific data

    order: Mapped[Order] = relationship(back_populates="payment")
