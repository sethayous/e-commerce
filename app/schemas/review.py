"""Product review request and response schemas."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

MAX_REVIEW_TITLE_LENGTH = 255
MAX_REVIEW_BODY_LENGTH = 5000


def normalize_review_title(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = value.strip()
    if not normalized:
        return None
    if len(normalized) > MAX_REVIEW_TITLE_LENGTH:
        raise ValueError(
            f"Review title cannot exceed {MAX_REVIEW_TITLE_LENGTH} characters"
        )
    return normalized


def normalize_review_body(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = value.strip()
    if not normalized:
        return None
    if len(normalized) > MAX_REVIEW_BODY_LENGTH:
        raise ValueError(
            f"Review body cannot exceed {MAX_REVIEW_BODY_LENGTH} characters"
        )
    return normalized


class ReviewCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_id: UUID
    rating: int = Field(ge=1, le=5)
    title: str | None = Field(default=None, max_length=MAX_REVIEW_TITLE_LENGTH)
    body: str | None = Field(default=None, max_length=MAX_REVIEW_BODY_LENGTH)

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str | None) -> str | None:
        return normalize_review_title(value)

    @field_validator("body")
    @classmethod
    def validate_body(cls, value: str | None) -> str | None:
        return normalize_review_body(value)


class ReviewUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rating: int | None = Field(default=None, ge=1, le=5)
    title: str | None = Field(default=None, max_length=MAX_REVIEW_TITLE_LENGTH)
    body: str | None = Field(default=None, max_length=MAX_REVIEW_BODY_LENGTH)

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str | None) -> str | None:
        return normalize_review_title(value)

    @field_validator("body")
    @classmethod
    def validate_body(cls, value: str | None) -> str | None:
        return normalize_review_body(value)

    @model_validator(mode="after")
    def require_valid_changes(self) -> "ReviewUpdateRequest":
        if not self.model_fields_set:
            raise ValueError("At least one review field must be provided")
        if "rating" in self.model_fields_set and self.rating is None:
            raise ValueError("rating cannot be null")
        return self


class ReviewResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID
    product_id: UUID
    rating: int = Field(ge=1, le=5)
    title: str | None = None
    body: str | None = None
    is_verified_purchase: bool
    is_approved: bool
    helpful_votes: int = Field(ge=0)
    created_at: datetime
    updated_at: datetime
