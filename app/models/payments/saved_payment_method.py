"""Customer-owned saved payment method references."""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    UUID,
    Boolean,
    CheckConstraint,
    ForeignKey,
    SmallInteger,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.mutable import MutableDict
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database.session import Base
from app.models.mixins.timestamp import TimestampMixin

if TYPE_CHECKING:
    from app.models.auth.user import User


class SavedPaymentMethod(TimestampMixin, Base):
    """Non-sensitive card summary backed by a Stripe PaymentMethod."""

    __tablename__ = "saved_payment_methods"
    __table_args__ = (
        CheckConstraint(
            "exp_month >= 1 AND exp_month <= 12",
            name="exp_month_between_1_and_12",
        ),
        UniqueConstraint(
            "provider",
            "provider_payment_method_id",
            name="uq_saved_payment_methods_provider_reference",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    provider: Mapped[str] = mapped_column(String(20), default="stripe", nullable=False)
    provider_customer_id: Mapped[str] = mapped_column(
        String(255), nullable=False, index=True
    )
    provider_payment_method_id: Mapped[str] = mapped_column(String(255), nullable=False)
    label: Mapped[str] = mapped_column(
        String(50), default="Payment card", nullable=False
    )
    card_brand: Mapped[str] = mapped_column(String(50), nullable=False)
    card_last4: Mapped[str] = mapped_column(String(4), nullable=False)
    exp_month: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    exp_year: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    cardholder_name: Mapped[str | None] = mapped_column(String(255))
    billing_address: Mapped[dict[str, Any] | None] = mapped_column(
        MutableDict.as_mutable(JSONB)
    )
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    user: Mapped["User"] = relationship(back_populates="saved_payment_methods")
