from __future__ import annotations

import uuid
from decimal import Decimal
from typing import TYPE_CHECKING, Optional

from sqlalchemy import UUID, Boolean, ForeignKey, Numeric, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.mutable import MutableDict
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database.session import Base
from app.models.mixins.timestamp import TimestampMixin

if TYPE_CHECKING:
    from app.models.cart.cart_item import CartItem
    from app.models.catalog.product import Product
    from app.models.inventory.inventory import Inventory
    from app.models.orders.order_item import OrderItem


# ═════════════════════════════════════════════════════════════════════════════
# PRODUCT VARIANT
# ═════════════════════════════════════════════════════════════════════════════


class ProductVariant(TimestampMixin, Base):
    __tablename__ = "product_variants"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)  # e.g. "Red / XL"
    sku: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    price_modifier: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("0.00")
    )
    attributes: Mapped[Optional[dict]] = mapped_column(
        MutableDict.as_mutable(JSONB)
    )  # {"color": "Red", "size": "XL"}
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    product: Mapped["Product"] = relationship(back_populates="variants")
    cart_items: Mapped[list["CartItem"]] = relationship(
        back_populates="variant",
        passive_deletes=True,
    )
    order_items: Mapped[list["OrderItem"]] = relationship(
        back_populates="variant",
        passive_deletes=True,
    )
    inventory: Mapped[Optional["Inventory"]] = relationship(
        back_populates="variant",
        uselist=False,
        cascade="all, delete-orphan",
        single_parent=True,
    )
