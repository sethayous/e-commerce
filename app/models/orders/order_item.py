from __future__ import annotations

import uuid
from decimal import Decimal
from typing import TYPE_CHECKING, Optional

from sqlalchemy import UUID, CheckConstraint, ForeignKey, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database.session import Base

if TYPE_CHECKING:
    from app.models.catalog.product import Product
    from app.models.catalog.product_variant import ProductVariant
    from app.models.auth.user import User
    from app.models.orders.order import Order
    from app.models.orders.order_fulfillment import OrderFulfillment


class OrderItem(Base):
    __tablename__ = "order_items"
    __table_args__ = (
        CheckConstraint(
            "quantity > 0",
            name="quantity_positive",
        ),
        CheckConstraint(
            "unit_price >= 0",
            name="unit_price_nonnegative",
        ),
        CheckConstraint(
            "total_price >= 0",
            name="total_price_nonnegative",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    vendor_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    fulfillment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("order_fulfillments.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    variant_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("product_variants.id", ondelete="SET NULL"),
        index=True,
    )
    product_name: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )  # snapshot
    variant_name: Mapped[Optional[str]] = mapped_column(String(100))
    sku: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )
    quantity: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )
    unit_price: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        nullable=False,
    )
    total_price: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        nullable=False,
    )

    order: Mapped["Order"] = relationship(back_populates="items")
    fulfillment: Mapped["OrderFulfillment"] = relationship(back_populates="items")
    vendor: Mapped["User"] = relationship(foreign_keys=[vendor_id])
    product: Mapped["Product"] = relationship(back_populates="order_items")
    variant: Mapped[Optional["ProductVariant"]] = relationship(
        back_populates="order_items"
    )

    @property
    def product_image_url(self) -> str | None:
        """Return the current primary product image for customer order history."""
        images = list(self.product.images) if self.product is not None else []
        if not images:
            return None
        primary = next((image for image in images if image.is_primary), None)
        selected = primary or min(images, key=lambda image: image.sort_order)
        return selected.url
