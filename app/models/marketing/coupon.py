from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Optional

from sqlalchemy import (
    UUID,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database.session import Base
from app.models.mixins.timestamp import TimestampMixin

if TYPE_CHECKING:
    from app.models.auth.user import User
    from app.models.cart.cart import Cart
    from app.models.orders.order import Order


class Coupon(TimestampMixin, Base):
    __tablename__ = "coupons"
    __table_args__ = (
        CheckConstraint(
            "discount_type IN ('percentage', 'fixed')",
            name="ck_coupons_discount_type",
        ),
        CheckConstraint(
            "discount_value > 0",
            name="ck_coupons_discount_value_positive",
        ),
        CheckConstraint(
            "discount_type <> 'percentage' OR discount_value <= 100",
            name="ck_coupons_percentage_max_100",
        ),
        CheckConstraint(
            "minimum_order_amount >= 0",
            name="ck_coupons_minimum_order_nonnegative",
        ),
        CheckConstraint(
            "current_uses >= 0",
            name="ck_coupons_current_uses_nonnegative",
        ),
        CheckConstraint(
            "max_uses IS NULL OR max_uses > 0",
            name="ck_coupons_max_uses_positive",
        ),
        CheckConstraint(
            "usage_limit_per_user IS NULL OR usage_limit_per_user > 0",
            name="ck_coupons_user_limit_positive",
        ),
        CheckConstraint(
            "starts_at IS NULL OR expires_at IS NULL OR starts_at < expires_at",
            name="ck_coupons_valid_date_range",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    code: Mapped[str] = mapped_column(
        String(50), unique=True, nullable=False, index=True
    )
    description: Mapped[Optional[str]] = mapped_column(String(255))
    discount_type: Mapped[str] = mapped_column(
        String(20), nullable=False
    )  # percentage | fixed
    discount_value: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    minimum_order_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("0.00")
    )
    max_uses: Mapped[Optional[int]] = mapped_column(Integer)
    current_uses: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    usage_limit_per_user: Mapped[Optional[int]] = mapped_column(Integer)

    starts_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        index=True,
    )

    updated_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        index=True,
    )

    orders: Mapped[list["Order"]] = relationship(back_populates="coupon")
    carts: Mapped[list["Cart"]] = relationship(back_populates="coupon")
    created_by_user: Mapped[Optional["User"]] = relationship(foreign_keys=[created_by])
    updated_by_user: Mapped[Optional["User"]] = relationship(foreign_keys=[updated_by])
