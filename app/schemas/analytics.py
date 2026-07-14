"""Behavior analytics event schemas."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums.analytics import EventType


class BehaviorEventCreateRequest(BaseModel):
    session_id: str | None = Field(default=None, max_length=255)
    product_id: UUID | None = None
    event_type: EventType
    event_data: dict | None = None


class BehaviorEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID | None = None
    session_id: str | None = None
    product_id: UUID | None = None
    event_type: EventType
    event_data: dict | None = None
    created_at: datetime
