"""Product review request and response schemas."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ReviewCreateRequest(BaseModel):
    product_id: UUID
    rating: int = Field(ge=1, le=5)
    title: str | None = Field(default=None, max_length=255)
    body: str | None = None


class ReviewUpdateRequest(BaseModel):
    rating: int | None = Field(default=None, ge=1, le=5)
    title: str | None = Field(default=None, max_length=255)
    body: str | None = None

    @model_validator(mode="after")
    def require_at_least_one_field(self) -> "ReviewUpdateRequest":
        if not self.model_fields_set:
            raise ValueError("At least one review field must be provided")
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
