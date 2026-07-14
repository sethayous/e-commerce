"""Chatbot-conversation persistence queries."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.analytics.chatbot_conversation import ChatbotConversation
from app.repositories.base import BaseRepository, PageResult


class ChatbotConversationRepository(BaseRepository[ChatbotConversation]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(ChatbotConversation, db)

    async def get_by_session_id(
        self,
        session_id: str,
        *,
        unresolved_only: bool = False,
        for_update: bool = False,
    ) -> ChatbotConversation | None:
        stmt = select(ChatbotConversation).where(
            ChatbotConversation.session_id == session_id.strip()
        )
        if unresolved_only:
            stmt = stmt.where(ChatbotConversation.is_resolved.is_(False))
        if for_update:
            stmt = stmt.with_for_update()

        result = await self._db.execute(stmt)
        return result.scalar_one_or_none()

    async def list_for_user(
        self,
        user_id: UUID,
        *,
        page: int = 1,
        page_size: int = 20,
    ) -> PageResult[ChatbotConversation]:
        return await self.paginate(
            page=page,
            page_size=page_size,
            filters=[ChatbotConversation.user_id == user_id],
            order_by=ChatbotConversation.updated_at.desc(),
        )

    async def list_unresolved(
        self,
        *,
        page: int = 1,
        page_size: int = 50,
    ) -> PageResult[ChatbotConversation]:
        return await self.paginate(
            page=page,
            page_size=page_size,
            filters=[ChatbotConversation.is_resolved.is_(False)],
            order_by=ChatbotConversation.created_at.asc(),
        )
