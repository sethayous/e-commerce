"""Chatbot conversation schemas."""

from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

MAX_CHATBOT_MESSAGES = 200
MAX_CHATBOT_INITIAL_MESSAGES = 50
MAX_CHATBOT_MESSAGE_LENGTH = 4000
MAX_CHATBOT_METADATA_BYTES = 2048
MAX_CHATBOT_METADATA_KEYS = 20
MAX_CHATBOT_METADATA_DEPTH = 3
MAX_CHATBOT_METADATA_STRING = 500

_SESSION_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,254}$")


def _validate_metadata_value(value: Any, depth: int) -> None:
    if depth > MAX_CHATBOT_METADATA_DEPTH:
        raise ValueError("Message metadata is nested too deeply")
    if isinstance(value, dict):
        if len(value) > MAX_CHATBOT_METADATA_KEYS:
            raise ValueError("Message metadata has too many keys")
        for key, item in value.items():
            if not isinstance(key, str) or not key or len(key) > 64:
                raise ValueError("Message metadata keys must be short strings")
            _validate_metadata_value(item, depth + 1)
    elif isinstance(value, list):
        if len(value) > MAX_CHATBOT_METADATA_KEYS:
            raise ValueError("Message metadata lists are too long")
        for item in value:
            _validate_metadata_value(item, depth + 1)
    elif isinstance(value, str):
        if len(value) > MAX_CHATBOT_METADATA_STRING:
            raise ValueError("Message metadata strings are too long")
    elif value is None or isinstance(value, (bool, int, float)):
        return
    else:
        raise ValueError("Message metadata must contain only JSON values")


def normalize_chat_metadata(
    value: dict[str, Any] | None,
) -> dict[str, Any] | None:
    """Validate and return bounded JSON metadata for a chat message."""
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError("Message metadata must be a JSON object")
    _validate_metadata_value(value, 1)
    try:
        encoded = json.dumps(value, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError("Message metadata must be JSON serializable") from exc
    if len(encoded.encode("utf-8")) > MAX_CHATBOT_METADATA_BYTES:
        raise ValueError("Message metadata is too large")
    return value


def normalize_chat_content(value: str) -> str:
    normalized = value.strip()
    if not normalized:
        raise ValueError("Chatbot message content cannot be empty")
    if len(normalized) > MAX_CHATBOT_MESSAGE_LENGTH:
        raise ValueError(
            f"Chatbot message content cannot exceed {MAX_CHATBOT_MESSAGE_LENGTH} characters"
        )
    return normalized


def normalize_chat_session_id(value: str) -> str:
    normalized = value.strip()
    if not normalized:
        raise ValueError("session_id cannot be empty")
    if not _SESSION_ID_PATTERN.fullmatch(normalized):
        raise ValueError(
            "session_id must be 1-255 characters of letters, digits, '.', '_', ':' or '-'"
        )
    return normalized


class ChatbotClientMessage(BaseModel):
    """A client-authored message; clients may only submit user messages."""

    model_config = ConfigDict(extra="forbid")

    role: Literal["user"] = "user"
    content: str = Field(min_length=1, max_length=MAX_CHATBOT_MESSAGE_LENGTH)
    metadata: dict[str, Any] | None = None

    @field_validator("content")
    @classmethod
    def validate_content(cls, value: str) -> str:
        return normalize_chat_content(value)

    @field_validator("metadata")
    @classmethod
    def validate_metadata(
        cls, value: dict[str, Any] | None
    ) -> dict[str, Any] | None:
        return normalize_chat_metadata(value)


class ChatbotStoredMessageInput(BaseModel):
    """Admin-supplied stored message payload."""

    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "assistant", "system", "tool"]
    content: str = Field(min_length=1, max_length=MAX_CHATBOT_MESSAGE_LENGTH)
    metadata: dict[str, Any] | None = None

    @field_validator("content")
    @classmethod
    def validate_content(cls, value: str) -> str:
        return normalize_chat_content(value)

    @field_validator("metadata")
    @classmethod
    def validate_metadata(
        cls, value: dict[str, Any] | None
    ) -> dict[str, Any] | None:
        return normalize_chat_metadata(value)


class ChatbotConversationCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: str = Field(min_length=1, max_length=255)
    messages: list[ChatbotClientMessage] = Field(
        default_factory=list, max_length=MAX_CHATBOT_INITIAL_MESSAGES
    )

    @field_validator("session_id")
    @classmethod
    def validate_session_id(cls, value: str) -> str:
        return normalize_chat_session_id(value)


class ChatbotConversationUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    messages: list[ChatbotStoredMessageInput] | None = Field(
        default=None, max_length=MAX_CHATBOT_MESSAGES
    )
    is_resolved: bool | None = None
    satisfaction_rating: int | None = Field(default=None, ge=1, le=5)

    @model_validator(mode="after")
    def require_at_least_one_field(self) -> "ChatbotConversationUpdateRequest":
        if not self.model_fields_set:
            raise ValueError("At least one conversation field must be provided")
        if "messages" in self.model_fields_set and self.messages is None:
            raise ValueError("messages cannot be null")
        return self


class ChatbotConversationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID | None = None
    session_id: str
    messages: list[dict[str, Any]]
    is_resolved: bool
    satisfaction_rating: int | None = Field(default=None, ge=1, le=5)
    guest_token: str | None = None
    created_at: datetime
    updated_at: datetime
