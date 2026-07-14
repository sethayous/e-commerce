"""Chatbot-conversation service."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions.http import NotFoundException, ValidationException
from app.models.analytics.chatbot_conversation import ChatbotConversation
from app.repositories.base import PageResult
from app.repositories.chatbot_repository import ChatbotConversationRepository
from app.schemas.chatbot import (
    ChatbotConversationCreateRequest,
    ChatbotConversationUpdateRequest,
)


class ChatbotService:
    """Manage conversation state independently from an LLM provider."""

    def __init__(self, db: AsyncSession) -> None:
        self._conversations = ChatbotConversationRepository(db)

    async def get_or_create(
        self,
        payload: ChatbotConversationCreateRequest,
        *,
        user_id: UUID | None = None,
    ) -> ChatbotConversation:
        conversation = await self._conversations.get_by_session_id(
            payload.session_id,
            unresolved_only=True,
            for_update=True,
        )
        if conversation is not None:
            if user_id is not None and conversation.user_id is None:
                await self._conversations.update(
                    conversation,
                    user_id=user_id,
                    refresh=False,
                )
            return conversation

        return await self._conversations.create(
            user_id=user_id,
            session_id=payload.session_id.strip(),
            messages=list(payload.messages),
        )

    async def get_by_session(
        self,
        session_id: str,
    ) -> ChatbotConversation:
        normalized_session = session_id.strip()
        if not normalized_session:
            raise ValidationException("session_id cannot be empty")
        if len(normalized_session) > 255:
            raise ValidationException("session_id cannot exceed 255 characters")
        conversation = await self._conversations.get_by_session_id(
            normalized_session
        )
        if conversation is None:
            raise NotFoundException("ChatbotConversation", normalized_session)
        return conversation

    async def append_message(
        self,
        session_id: str,
        *,
        role: str,
        content: str,
        metadata: dict[str, Any] | None = None,
        user_id: UUID | None = None,
    ) -> ChatbotConversation:
        role = role.strip().lower()
        if role not in {"user", "assistant", "system", "tool"}:
            raise ValidationException("Unsupported chatbot message role")
        if not content.strip():
            raise ValidationException("Chatbot message content cannot be empty")

        normalized_session = session_id.strip()
        if not normalized_session:
            raise ValidationException("session_id cannot be empty")
        if len(normalized_session) > 255:
            raise ValidationException("session_id cannot exceed 255 characters")
        normalized_content = content.strip()

        conversation = await self._conversations.get_by_session_id(
            normalized_session,
            unresolved_only=True,
            for_update=True,
        )
        if conversation is None:
            conversation = await self._conversations.create(
                user_id=user_id,
                session_id=normalized_session,
                messages=[],
            )

        conversation.messages.append(
            {
                "role": role,
                "content": normalized_content,
                **({"metadata": metadata} if metadata else {}),
            }
        )
        values = {}
        if user_id is not None and conversation.user_id is None:
            values["user_id"] = user_id
        return await self._conversations.update(
            conversation,
            values,
            refresh=False,
        )

    async def update(
        self,
        conversation_id: UUID,
        payload: ChatbotConversationUpdateRequest,
    ) -> ChatbotConversation:
        conversation = await self._conversations.get_by_id(
            conversation_id,
            for_update=True,
        )
        if conversation is None:
            raise NotFoundException("ChatbotConversation", conversation_id)

        values = payload.model_dump(exclude_unset=True)
        if not values:
            raise ValidationException("At least one conversation field is required")
        return await self._conversations.update(conversation, values)

    async def resolve(
        self,
        conversation_id: UUID,
        *,
        satisfaction_rating: int | None = None,
    ) -> ChatbotConversation:
        if satisfaction_rating is not None and not 1 <= satisfaction_rating <= 5:
            raise ValidationException("satisfaction_rating must be between 1 and 5")
        conversation = await self._conversations.get_by_id(
            conversation_id,
            for_update=True,
        )
        if conversation is None:
            raise NotFoundException("ChatbotConversation", conversation_id)
        return await self._conversations.update(
            conversation,
            is_resolved=True,
            satisfaction_rating=satisfaction_rating,
        )

    async def list_for_user(
        self,
        user_id: UUID,
        *,
        page: int = 1,
        page_size: int = 20,
    ) -> PageResult[ChatbotConversation]:
        return await self._conversations.list_for_user(
            user_id,
            page=page,
            page_size=page_size,
        )

    async def list_unresolved(
        self,
        *,
        page: int = 1,
        page_size: int = 50,
    ) -> PageResult[ChatbotConversation]:
        return await self._conversations.list_unresolved(
            page=page,
            page_size=page_size,
        )
