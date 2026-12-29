"""Chatbot-conversation service."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from typing import Any
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions.http import (
    ConflictException,
    ForbiddenException,
    NotFoundException,
    ValidationException,
)
from app.models.analytics.chatbot_conversation import ChatbotConversation
from app.repositories.base import PageResult
from app.repositories.chatbot_repository import ChatbotConversationRepository
from app.schemas.chatbot import (
    MAX_CHATBOT_MESSAGES,
    ChatbotConversationCreateRequest,
    ChatbotConversationUpdateRequest,
    normalize_chat_content,
    normalize_chat_metadata,
    normalize_chat_session_id,
)


def _hash_guest_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class ChatbotService:
    """Manage conversation state independently from an LLM provider."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db
        self._conversations = ChatbotConversationRepository(db)

    @staticmethod
    def _normalize_session_id(session_id: str) -> str:
        try:
            return normalize_chat_session_id(session_id)
        except ValueError as exc:
            raise ValidationException(str(exc)) from exc

    @staticmethod
    def _client_messages(payload: ChatbotConversationCreateRequest) -> list[dict]:
        messages: list[dict] = []
        for message in payload.messages:
            entry: dict[str, Any] = {
                "role": "user",
                "content": message.content,
            }
            if message.metadata:
                entry["metadata"] = message.metadata
            messages.append(entry)
        return messages

    @staticmethod
    def _authorize_guest(
        conversation: ChatbotConversation,
        guest_token: str | None,
    ) -> None:
        if conversation.user_id is not None or not conversation.guest_token_hash:
            raise ForbiddenException(
                "This conversation requires an authenticated account"
            )
        if not guest_token:
            raise ForbiddenException("A chatbot capability token is required")
        expected = conversation.guest_token_hash
        provided = _hash_guest_token(guest_token)
        if not hmac.compare_digest(expected, provided):
            raise ForbiddenException("Invalid chatbot capability token")

    def _authorize_access(
        self,
        conversation: ChatbotConversation,
        *,
        user_id: UUID | None,
        guest_token: str | None,
    ) -> None:
        if user_id is not None:
            if conversation.user_id != user_id:
                raise NotFoundException(
                    "ChatbotConversation", conversation.session_id
                )
            return
        if conversation.user_id is not None:
            raise ForbiddenException(
                "This conversation requires an authenticated account"
            )
        self._authorize_guest(conversation, guest_token)

    def _resolve_existing_for_create(
        self,
        conversation: ChatbotConversation,
        *,
        user_id: UUID | None,
        guest_token: str | None,
    ) -> tuple[ChatbotConversation, str | None]:
        if user_id is not None:
            if conversation.user_id != user_id:
                raise ConflictException(
                    "Chatbot session belongs to another account or guest"
                )
            return conversation, None
        if conversation.user_id is not None:
            raise ConflictException(
                "Chatbot session belongs to another account or guest"
            )
        if guest_token and conversation.guest_token_hash:
            if hmac.compare_digest(
                conversation.guest_token_hash,
                _hash_guest_token(guest_token),
            ):
                return conversation, None
        raise ConflictException("Chatbot session already exists")

    async def get_or_create(
        self,
        payload: ChatbotConversationCreateRequest,
        *,
        user_id: UUID | None = None,
        guest_token: str | None = None,
    ) -> tuple[ChatbotConversation, str | None]:
        normalized_session = self._normalize_session_id(payload.session_id)
        initial_messages = self._client_messages(payload)

        existing = await self._conversations.get_by_session_id(normalized_session)
        if existing is not None:
            return self._resolve_existing_for_create(
                existing,
                user_id=user_id,
                guest_token=guest_token,
            )

        issued_guest_token: str | None = None
        guest_token_hash: str | None = None
        if user_id is None:
            issued_guest_token = secrets.token_urlsafe(32)
            guest_token_hash = _hash_guest_token(issued_guest_token)

        try:
            async with self._db.begin_nested():
                conversation = await self._conversations.create(
                    user_id=user_id,
                    session_id=normalized_session,
                    guest_token_hash=guest_token_hash,
                    messages=initial_messages,
                )
        except IntegrityError:
            existing = await self._conversations.get_by_session_id(
                normalized_session
            )
            if existing is None:
                raise
            return self._resolve_existing_for_create(
                existing,
                user_id=user_id,
                guest_token=guest_token,
            )
        return conversation, issued_guest_token

    async def get_by_session(
        self,
        session_id: str,
        *,
        user_id: UUID | None = None,
        guest_token: str | None = None,
    ) -> ChatbotConversation:
        normalized_session = self._normalize_session_id(session_id)
        conversation = await self._conversations.get_by_session_id(normalized_session)
        if conversation is None:
            raise NotFoundException("ChatbotConversation", normalized_session)
        self._authorize_access(
            conversation,
            user_id=user_id,
            guest_token=guest_token,
        )
        return conversation

    async def append_message(
        self,
        session_id: str,
        *,
        role: str,
        content: str,
        metadata: dict[str, Any] | None = None,
        user_id: UUID | None = None,
        guest_token: str | None = None,
    ) -> ChatbotConversation:
        if (role or "").strip().lower() != "user":
            raise ValidationException("Clients may only append user messages")
        try:
            normalized_content = normalize_chat_content(content)
            normalized_metadata = normalize_chat_metadata(metadata)
        except ValueError as exc:
            raise ValidationException(str(exc)) from exc

        normalized_session = self._normalize_session_id(session_id)
        message: dict[str, Any] = {
            "role": "user",
            "content": normalized_content,
        }
        if normalized_metadata:
            message["metadata"] = normalized_metadata

        conversation = await self._conversations.get_by_session_id(
            normalized_session,
            for_update=True,
        )
        if conversation is None:
            if user_id is None:
                raise NotFoundException("ChatbotConversation", normalized_session)
            try:
                async with self._db.begin_nested():
                    return await self._conversations.create(
                        user_id=user_id,
                        session_id=normalized_session,
                        messages=[message],
                    )
            except IntegrityError:
                conversation = await self._conversations.get_by_session_id(
                    normalized_session,
                    for_update=True,
                )
                if conversation is None:
                    raise

        self._authorize_access(
            conversation,
            user_id=user_id,
            guest_token=guest_token,
        )
        existing_messages = list(conversation.messages or [])
        if len(existing_messages) >= MAX_CHATBOT_MESSAGES:
            raise ValidationException(
                f"Conversation cannot exceed {MAX_CHATBOT_MESSAGES} messages"
            )
        existing_messages.append(message)
        return await self._conversations.update(
            conversation,
            {"messages": existing_messages, "is_resolved": False},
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
        if "messages" in values and values["messages"] is not None:
            if len(values["messages"]) > MAX_CHATBOT_MESSAGES:
                raise ValidationException(
                    f"Conversation cannot exceed {MAX_CHATBOT_MESSAGES} messages"
                )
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
