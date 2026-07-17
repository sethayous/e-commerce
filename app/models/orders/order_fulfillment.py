from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Optional

from sqlalchemy import UUID, DateTime, Enum, ForeignKey, Index, Numeric, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database.session import Base
from app.models.enums.order import OrderStatus
from app.models.enums.payment import PaymentStatus
from app.models.mixins.timestamp import TimestampMixin

if TYPE_CHECKING:
    from app.models.auth.user import User
    from app.models.orders.order import Order
    from app.models.orders.order_item import OrderItem


class OrderFulfillment(TimestampMixin, Base):
    """A vendor-owned fulfillment inside one customer order."""

    __tablename__ = "order_fulfillments"
    __table_args__ = (
        UniqueConstraint("order_id", "vendor_id", name="uq_order_fulfillment_vendor"),
        Index("ix_order_fulfillments_vendor_status", "vendor_id", "status"),
        Index("ix_order_fulfillments_order", "order_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), nullable=False
    )
    vendor_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    status: Mapped[OrderStatus] = mapped_column(
        Enum(OrderStatus), default=OrderStatus.PENDING, nullable=False
    )
    payment_status: Mapped[PaymentStatus] = mapped_column(
        Enum(PaymentStatus), default=PaymentStatus.PENDING, nullable=False
    )

    subtotal: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    shipping_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("0.00"), nullable=False
    )
    total_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    payment_submitted_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True)
    )
    payment_confirmed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True)
    )

    order: Mapped["Order"] = relationship(back_populates="fulfillments")
    vendor: Mapped["User"] = relationship(
        foreign_keys=[vendor_id], back_populates="order_fulfillments"
    )
    items: Mapped[list["OrderItem"]] = relationship(
        back_populates="fulfillment", cascade="all, delete-orphan"
    )

    @property
    def vendor_name(self) -> str:
        return self.vendor.full_name

    @property
    def vendor_username(self) -> str:
        return self.vendor.username

    @property
    def vendor_avatar_url(self) -> str | None:
        return self.vendor.avatar_url

    @property
    def aba_qr_url(self) -> str | None:
        return self.vendor.aba_qr_url
