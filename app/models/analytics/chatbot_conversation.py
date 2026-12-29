# ═════════════════════════════════════════════════════════════════════════════
# CHATBOT CONVERSATION
# ═════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, Optional

from sqlalchemy import (
    UUID,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
)
from sqlalchemy.ext.mutable import MutableList
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database.session import Base
from app.core.database.types import JSONType
from app.models.mixins.timestamp import TimestampMixin

if TYPE_CHECKING:
    from app.models.auth.user import User


class ChatbotConversation(TimestampMixin, Base):
    __tablename__ = "chatbot_conversations"
    __table_args__ = (
        CheckConstraint(
            "satisfaction_rating IS NULL OR satisfaction_rating BETWEEN 1 AND 5",
            name="satisfaction_rating_range",
        ),
        Index(
            "ix_chatbot_conversations_session_id",
            "session_id",
            unique=True,
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    guest_token_hash: Mapped[Optional[str]] = mapped_column(String(64))
    session_id: Mapped[str] = mapped_column(String(255), nullable=False)
    messages: Mapped[list[dict]] = mapped_column(
        # Copy the shared JSON type so MutableList tracking is scoped to this
        # column instead of every JSONType column using MutableDict.
        MutableList.as_mutable(JSONType.copy()),
        default=list,
    )
    is_resolved: Mapped[bool] = mapped_column(Boolean, default=False)
    satisfaction_rating: Mapped[Optional[int]] = mapped_column(Integer)  # 1–5

    user: Mapped[Optional["User"]] = relationship(
        back_populates="chatbot_conversations"
    )
