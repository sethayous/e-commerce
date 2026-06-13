from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, Optional

from sqlalchemy import UUID, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database.session import Base
from app.models.mixins.timestamp import TimestampMixin

if TYPE_CHECKING:
    from app.models.catalog.product import Product


# ═════════════════════════════════════════════════════════════════════════════
# INVENTORY
# ═════════════════════════════════════════════════════════════════════════════


class Inventory(TimestampMixin, Base):
    __tablename__ = "inventory"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    quantity_available: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    quantity_reserved: Mapped[int] = mapped_column(
        Integer, default=0, nullable=False
    )  # in active orders
    reorder_point: Mapped[int] = mapped_column(Integer, default=10)
    reorder_quantity: Mapped[int] = mapped_column(Integer, default=50)
    warehouse_location: Mapped[Optional[str]] = mapped_column(String(100))

    product: Mapped["Product"] = relationship(back_populates="inventory")

    @property
    def quantity_on_hand(self) -> int:
        return self.quantity_available - self.quantity_reserved
