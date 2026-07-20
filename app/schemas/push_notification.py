"""Push-notification device API schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class PushDeviceRegisterRequest(BaseModel):
    token: str = Field(min_length=20, max_length=4096)
    platform: Literal["android", "ios"]
    device_id: str | None = Field(default=None, max_length=255)
    app_version: str | None = Field(default=None, max_length=50)


class PushDeviceDeleteRequest(BaseModel):
    token: str = Field(min_length=20, max_length=4096)


class PushDeviceResponse(BaseModel):
    id: UUID
    platform: str
    device_id: str | None
    app_version: str | None
    is_active: bool
    last_seen_at: datetime

    model_config = {"from_attributes": True}
