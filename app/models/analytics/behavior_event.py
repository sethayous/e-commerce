# ═════════════════════════════════════════════════════════════════════════════
# BEHAVIOR EVENT
# ═════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Optional

from sqlalchemy import UUID, DateTime, Enum, ForeignKey, Index, String, func
from sqlalchemy.ext.mutable import MutableDict
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database.session import Base
from app.core.database.types import JSONType
from app.models.enums.analytics import EventType

if TYPE_CHECKING:
    from app.models.auth.user import User
    from app.models.catalog.product import Product


class BehaviorEvent(Base):
    """
    Append-only event log for user behavior analytics.
    Powers the recommendation engine and analytics dashboards.
    Partitioned by month in production (range partitioning on created_at).
    """

    __tablename__ = "behavior_events"
    __table_args__ = (
        Index("ix_behavior_user_product", "user_id", "product_id"),
        Index("ix_behavior_created_at", "created_at"),
        Index("ix_behavior_event_type", "event_type"),
        Index("ix_behavior_events_dedupe_key", "dedupe_key", unique=True),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    session_id: Mapped[Optional[str]] = mapped_column(String(255))
    product_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("products.id", ondelete="SET NULL")
    )
    event_type: Mapped[EventType] = mapped_column(Enum(EventType), nullable=False)
    dedupe_key: Mapped[Optional[str]] = mapped_column(String(128))
    event_data: Mapped[Optional[dict]] = mapped_column(
        MutableDict.as_mutable(JSONType)
    )  # search query, referrer, etc.
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    user: Mapped[Optional["User"]] = relationship(back_populates="behavior_events")
    product: Mapped[Optional["Product"]] = relationship(
        back_populates="behavior_events"
    )
