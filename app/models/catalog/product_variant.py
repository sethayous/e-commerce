from __future__ import annotations

import uuid
from decimal import Decimal
from typing import TYPE_CHECKING, Optional

from sqlalchemy import UUID, Boolean, ForeignKey, Integer, Numeric, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database.session import Base
from app.models.mixins.timestamp import TimestampMixin

if TYPE_CHECKING:
    from app.models.catalog.product import Product


# ═════════════════════════════════════════════════════════════════════════════
# PRODUCT VARIANT
# ═════════════════════════════════════════════════════════════════════════════


class ProductVariant(TimestampMixin, Base):
    __tablename__ = "product_variants"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)  # e.g. "Red / XL"
    sku: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    price_modifier: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("0.00")
    )
    attributes: Mapped[Optional[dict]] = mapped_column(
        JSONB
    )  # {"color": "Red", "size": "XL"}
    stock_quantity: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    product: Mapped["Product"] = relationship(back_populates="variants")
