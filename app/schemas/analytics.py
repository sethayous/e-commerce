"""Behavior analytics event schemas."""

from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums.analytics import EventType

MAX_EVENT_METADATA_BYTES = 2048
MAX_EVENT_METADATA_KEYS = 20
MAX_EVENT_METADATA_DEPTH = 3
MAX_EVENT_METADATA_STRING = 500

_SESSION_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,254}$")


def _validate_event_metadata_value(value: Any, depth: int) -> None:
    if depth > MAX_EVENT_METADATA_DEPTH:
        raise ValueError("Event metadata is nested too deeply")
    if isinstance(value, dict):
        if len(value) > MAX_EVENT_METADATA_KEYS:
            raise ValueError("Event metadata has too many keys")
        for key, item in value.items():
            if not isinstance(key, str) or not key or len(key) > 64:
                raise ValueError("Event metadata keys must be short strings")
            _validate_event_metadata_value(item, depth + 1)
    elif isinstance(value, list):
        if len(value) > MAX_EVENT_METADATA_KEYS:
            raise ValueError("Event metadata lists are too long")
        for item in value:
            _validate_event_metadata_value(item, depth + 1)
    elif isinstance(value, str):
        if len(value) > MAX_EVENT_METADATA_STRING:
            raise ValueError("Event metadata strings are too long")
    elif value is None or isinstance(value, (bool, int, float)):
        return
    else:
        raise ValueError("Event metadata must contain only JSON values")


def normalize_event_metadata(
    value: dict[str, Any] | None,
) -> dict[str, Any] | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError("Event metadata must be a JSON object")
    _validate_event_metadata_value(value, 1)
    try:
        encoded = json.dumps(value, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError("Event metadata must be JSON serializable") from exc
    if len(encoded.encode("utf-8")) > MAX_EVENT_METADATA_BYTES:
        raise ValueError("Event metadata is too large")
    return value


class BehaviorEventCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: str | None = Field(default=None, max_length=255)
    product_id: UUID | None = None
    event_type: EventType
    event_data: dict[str, Any] | None = None

    @field_validator("session_id")
    @classmethod
    def validate_session_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        if not normalized:
            return None
        if not _SESSION_ID_PATTERN.fullmatch(normalized):
            raise ValueError(
                "session_id must be 1-255 characters of letters, digits, "
                "'.', '_', ':' or '-'"
            )
        return normalized

    @field_validator("event_type")
    @classmethod
    def reject_client_purchase(cls, value: EventType) -> EventType:
        if value == EventType.PURCHASE:
            raise ValueError("Purchase events are recorded by the server")
        return value

    @field_validator("event_data")
    @classmethod
    def validate_event_data(
        cls, value: dict[str, Any] | None
    ) -> dict[str, Any] | None:
        return normalize_event_metadata(value)


class BehaviorEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID | None = None
    session_id: str | None = None
    product_id: UUID | None = None
    event_type: EventType
    event_data: dict | None = None
    created_at: datetime
