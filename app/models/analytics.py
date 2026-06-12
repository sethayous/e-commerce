# ═════════════════════════════════════════════════════════════════════════════
# ANALYTICS & RECOMMENDATIONS
# ═════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Optional

from sqlalchemy import UUID, Boolean, DateTime, ForeignKey, Index, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database.session import Base
from app.models.base import TimestampMixin
from app.models.user import User


class EventType(StrEnum):
    VIEW = "view"
    CLICK = "click"
    ADD_TO_CART = "add_to_cart"
    REMOVE_FROM_CART = "remove_from_cart"
    PURCHASE = "purchase"
    WISHLIST = "wishlist"
    SEARCH = "search"
    PAGE_VIEW = "page_view"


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
    event_type: Mapped[EventType] = mapped_column(String(30), nullable=False)
    event_data: Mapped[Optional[dict]] = mapped_column(
        "metadata", JSONB
    )  # search query, referrer, etc.
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    user: Mapped[Optional[User]] = relationship(back_populates="behavior_events")


class ChatbotConversation(TimestampMixin, Base):
    __tablename__ = "chatbot_conversations"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    session_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    messages: Mapped[list[dict]] = mapped_column(
        JSONB, default=list
    )  # [{role, content, ts}]
    is_resolved: Mapped[bool] = mapped_column(Boolean, default=False)
    satisfaction_rating: Mapped[Optional[int]] = mapped_column(Integer)  # 1–5
