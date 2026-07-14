"""Chatbot conversation schemas."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ChatbotConversationCreateRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=255)
    messages: list[dict[str, Any]] = Field(default_factory=list)


class ChatbotConversationUpdateRequest(BaseModel):
    messages: list[dict[str, Any]] | None = None
    is_resolved: bool | None = None
    satisfaction_rating: int | None = Field(default=None, ge=1, le=5)

    @model_validator(mode="after")
    def require_at_least_one_field(self) -> "ChatbotConversationUpdateRequest":
        if not self.model_fields_set:
            raise ValueError("At least one conversation field must be provided")
        return self


class ChatbotConversationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID | None = None
    session_id: str
    messages: list[dict[str, Any]]
    is_resolved: bool
    satisfaction_rating: int | None = Field(default=None, ge=1, le=5)
    created_at: datetime
    updated_at: datetime
