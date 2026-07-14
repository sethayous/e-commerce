"""Category request and response schemas."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class CategoryCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=150)
    description: str | None = None
    image_url: str | None = Field(default=None, max_length=500)
    parent_id: UUID | None = None
    is_active: bool = True
    sort_order: int = 0


class CategoryUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=150)
    description: str | None = None
    image_url: str | None = Field(default=None, max_length=500)
    parent_id: UUID | None = None
    is_active: bool | None = None
    sort_order: int | None = None

    @model_validator(mode="after")
    def require_at_least_one_field(self) -> "CategoryUpdateRequest":
        if not self.model_fields_set:
            raise ValueError("At least one category field must be provided")
        return self


class CategoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    slug: str
    description: str | None = None
    image_url: str | None = None
    parent_id: UUID | None = None
    is_active: bool
    sort_order: int
    created_at: datetime
    updated_at: datetime
