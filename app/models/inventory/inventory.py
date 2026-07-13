from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, Optional

from sqlalchemy import UUID, CheckConstraint, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database.session import Base
from app.models.mixins.timestamp import TimestampMixin

if TYPE_CHECKING:
    from app.models.catalog.product_variant import ProductVariant
    from app.models.inventory.inventory_transaction import InventoryTransaction


# ═════════════════════════════════════════════════════════════════════════════
# INVENTORY
# ═════════════════════════════════════════════════════════════════════════════


class Inventory(TimestampMixin, Base):
    __tablename__ = "inventory"
    __table_args__ = (
        CheckConstraint(
            "quantity_available >= 0",
            name="ck_inventory_quantity_available_nonnegative",
        ),
        CheckConstraint(
            "quantity_reserved >= 0",
            name="ck_inventory_quantity_reserved_nonnegative",
        ),
        CheckConstraint(
            "quantity_reserved <= quantity_available",
            name="ck_inventory_reserved_lte_available",
        ),
        CheckConstraint(
            "reorder_point >= 0",
            name="ck_inventory_reorder_point_nonnegative",
        ),
        CheckConstraint(
            "reorder_quantity >= 0",
            name="ck_inventory_reorder_quantity_nonnegative",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    variant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(
            "product_variants.id",
            ondelete="CASCADE",
        ),
        unique=True,
        nullable=False,
    )
    quantity_on_hand: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )
    quantity_reserved: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )  # in active orders
    reorder_point: Mapped[int] = mapped_column(Integer, default=10)
    reorder_quantity: Mapped[int] = mapped_column(Integer, default=50)
    warehouse_location: Mapped[Optional[str]] = mapped_column(String(100))

    variant: Mapped["ProductVariant"] = relationship(back_populates="inventory")
    transactions: Mapped[list["InventoryTransaction"]] = relationship(
        back_populates="inventory",
        passive_deletes=True,
    )

    @property
    def quantity_available(self) -> int:
        return max(0, self.quantity_on_hand - self.quantity_reserved)
