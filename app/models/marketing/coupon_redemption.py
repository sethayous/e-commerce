"""Coupon redemption records used to enforce per-customer usage limits."""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import UUID, ForeignKey, Index, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database.session import Base
from app.models.mixins.timestamp import TimestampMixin

if TYPE_CHECKING:
    from app.models.auth.user import User
    from app.models.marketing.coupon import Coupon
    from app.models.orders.order import Order


class CouponRedemption(TimestampMixin, Base):
    """One active coupon redemption tied to an order and its customer."""

    __tablename__ = "coupon_redemptions"
    __table_args__ = (
        UniqueConstraint(
            "coupon_id",
            "order_id",
            name="uq_coupon_redemptions_coupon_order",
        ),
        Index("ix_coupon_redemptions_coupon_user", "coupon_id", "user_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    coupon_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("coupons.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), nullable=False
    )

    coupon: Mapped["Coupon"] = relationship()
    user: Mapped["User"] = relationship()
    order: Mapped["Order"] = relationship()
