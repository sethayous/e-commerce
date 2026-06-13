# ═════════════════════════════════════════════════════════════════════════════
# CHATBOT CONVERSATION
# ═════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import uuid
from typing import Optional

from sqlalchemy import UUID, Boolean, ForeignKey, Integer, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database.session import Base
from app.models.mixins.timestamp import TimestampMixin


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
