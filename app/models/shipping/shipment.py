# ═════════════════════════════════════════════════════════════════════════════
# SHIPMENT
# ═════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Optional

from sqlalchemy import UUID, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database.session import Base
from app.models.mixins.timestamp import TimestampMixin

if TYPE_CHECKING:
    from app.models.orders.order import Order


class Shipment(TimestampMixin, Base):
    __tablename__ = "shipments"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("orders.id", ondelete="RESTRICT"), unique=True, nullable=False
    )
    carrier: Mapped[str] = mapped_column(String(100), nullable=False)
    tracking_number: Mapped[Optional[str]] = mapped_column(String(255), index=True)
    tracking_url: Mapped[Optional[str]] = mapped_column(String(500))
    shipped_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    estimated_delivery: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True)
    )
    delivered_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    order: Mapped["Order"] = relationship(back_populates="shipment")
