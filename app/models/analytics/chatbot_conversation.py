# ═════════════════════════════════════════════════════════════════════════════
# CHATBOT CONVERSATION
# ═════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, Optional

from sqlalchemy import UUID, Boolean, CheckConstraint, ForeignKey, Integer, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.mutable import MutableList
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database.session import Base
from app.models.mixins.timestamp import TimestampMixin

if TYPE_CHECKING:
    from app.models.auth.user import User


class ChatbotConversation(TimestampMixin, Base):
    __tablename__ = "chatbot_conversations"
    __table_args__ = (
        CheckConstraint(
            "satisfaction_rating IS NULL OR satisfaction_rating BETWEEN 1 AND 5",
            name="ck_chatbot_satisfaction_rating_range",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    session_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    messages: Mapped[list[dict]] = mapped_column(
        MutableList.as_mutable(JSONB),
        default=list,
    )  # [{role, content, ts}]
    is_resolved: Mapped[bool] = mapped_column(Boolean, default=False)
    satisfaction_rating: Mapped[Optional[int]] = mapped_column(Integer)  # 1–5

    user: Mapped[Optional["User"]] = relationship(
        back_populates="chatbot_conversations"
    )
