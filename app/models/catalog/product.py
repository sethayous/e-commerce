from __future__ import annotations

import uuid
from decimal import Decimal
from typing import TYPE_CHECKING, Optional

from sqlalchemy import (
    UUID,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.mutable import MutableDict
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database.session import Base
from app.models.mixins.timestamp import TimestampMixin

if TYPE_CHECKING:
    from app.models.analytics.behavior_event import BehaviorEvent
    from app.models.auth.user import User
    from app.models.catalog.category import Category
    from app.models.catalog.product_image import ProductImage
    from app.models.catalog.product_variant import ProductVariant
    from app.models.catalog.review import Review
    from app.models.catalog.wishlist_item import WishlistItem
    from app.models.orders.order_item import OrderItem


# ═════════════════════════════════════════════════════════════════════════════
# PRODUCT
# ═════════════════════════════════════════════════════════════════════════════


class Product(TimestampMixin, Base):
    __tablename__ = "products"
    __table_args__ = (
        Index(
            "ix_products_category_active",
            "category_id",
            "is_active",
        ),
        Index(
            "ix_products_vendor",
            "vendor_id",
        ),
        CheckConstraint(
            "base_price > 0",
            name="base_price_positive",
        ),
        CheckConstraint(
            "sale_price IS NULL OR sale_price > 0",
            name="sale_price_positive",
        ),
        CheckConstraint(
            "sale_price IS NULL OR sale_price < base_price",
            name="sale_price_below_base",
        ),
        CheckConstraint(
            "weight_kg IS NULL OR weight_kg > 0",
            name="weight_kg_positive",
        ),
    )
    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    vendor_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    category_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("categories.id", ondelete="RESTRICT"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    slug: Mapped[str] = mapped_column(
        String(300), unique=True, nullable=False, index=True
    )
    description: Mapped[Optional[str]] = mapped_column(Text)
    short_description: Mapped[Optional[str]] = mapped_column(String(500))
    base_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    sale_price: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 2))
    sku: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    weight_kg: Mapped[Optional[Decimal]] = mapped_column(Numeric(8, 3))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_featured: Mapped[bool] = mapped_column(Boolean, default=False)
    meta_title: Mapped[Optional[str]] = mapped_column(String(255))
    meta_description: Mapped[Optional[str]] = mapped_column(String(500))
    attributes: Mapped[Optional[dict]] = mapped_column(
        MutableDict.as_mutable(JSONB)
    )  # flexible product attributes
    average_rating: Mapped[Decimal] = mapped_column(
        Numeric(3, 2), default=Decimal("0.00")
    )
    review_count: Mapped[int] = mapped_column(Integer, default=0)
    view_count: Mapped[int] = mapped_column(Integer, default=0)

    category: Mapped["Category"] = relationship(back_populates="products")
    variants: Mapped[list["ProductVariant"]] = relationship(
        back_populates="product", cascade="all, delete-orphan"
    )
    images: Mapped[list["ProductImage"]] = relationship(
        back_populates="product", cascade="all, delete-orphan"
    )
    reviews: Mapped[list["Review"]] = relationship(
        back_populates="product",
        passive_deletes=True,
    )
    order_items: Mapped[list["OrderItem"]] = relationship(back_populates="product")
    behavior_events: Mapped[list["BehaviorEvent"]] = relationship(
        back_populates="product"
    )
    wishlist_items: Mapped[list["WishlistItem"]] = relationship(
        back_populates="product",
        passive_deletes=True,
    )
    vendor: Mapped["User"] = relationship(
        foreign_keys=[vendor_id], back_populates="products"
    )
