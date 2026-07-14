from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, Optional

from sqlalchemy import UUID, CheckConstraint, Enum, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database.session import Base
from app.models.enums.inventory import InventoryTransactionType
from app.models.mixins.timestamp import TimestampMixin

if TYPE_CHECKING:
    from app.models.auth.user import User
    from app.models.inventory.inventory import Inventory


class InventoryTransaction(TimestampMixin, Base):
    __tablename__ = "inventory_transactions"
    __table_args__ = (
        CheckConstraint(
            "quantity <> 0",
            name="ck_inventory_transactions_quantity_nonzero",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    inventory_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("inventory.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    quantity: Mapped[int] = mapped_column(nullable=False)

    transaction_type: Mapped[InventoryTransactionType] = mapped_column(
        Enum(
            InventoryTransactionType,
            name="inventory_transaction_type",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
        ),
        nullable=False,
    )

    reference: Mapped[Optional[str]] = mapped_column(String(100))
    notes: Mapped[Optional[str]] = mapped_column(String(500))

    performed_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        index=True,
    )

    inventory: Mapped["Inventory"] = relationship(back_populates="transactions")

    user: Mapped[Optional["User"]] = relationship(foreign_keys=[performed_by])
