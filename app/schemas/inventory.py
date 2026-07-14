"""Inventory request and response schemas."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.enums.inventory import InventoryTransactionType


class InventoryResponse(BaseModel):
    """Inventory details for a product variant."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    variant_id: UUID
    quantity_on_hand: int = Field(ge=0)
    quantity_reserved: int = Field(ge=0)
    reorder_point: int = Field(ge=0)
    reorder_quantity: int = Field(ge=0)
    warehouse_location: str | None = None
    created_at: datetime
    updated_at: datetime

    @model_validator(mode="after")
    def validate_reserved_quantity(self) -> "InventoryResponse":
        if self.quantity_reserved > self.quantity_on_hand:
            raise ValueError("quantity_reserved cannot exceed quantity_on_hand")
        return self


class InventoryUpdateRequest(BaseModel):
    reorder_point: int | None = Field(default=None, ge=0)
    reorder_quantity: int | None = Field(default=None, ge=0)
    warehouse_location: str | None = Field(
        default=None,
        max_length=100,
    )

    @model_validator(mode="after")
    def require_at_least_one_field(self) -> "InventoryUpdateRequest":
        if not self.model_fields_set:
            raise ValueError("At least one inventory field must be provided")
        return self


class InventoryAdjustmentRequest(BaseModel):
    quantity: int
    transaction_type: InventoryTransactionType
    reference: str | None = Field(
        default=None,
        max_length=100,
    )
    notes: str | None = Field(
        default=None,
        max_length=500,
    )

    @field_validator("quantity")
    @classmethod
    def validate_nonzero_quantity(cls, value: int) -> int:
        if value == 0:
            raise ValueError("quantity must not be zero")
        return value


class InventoryTransactionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    inventory_id: UUID

    quantity: int
    transaction_type: InventoryTransactionType

    reference: str | None = None
    notes: str | None = None
    performed_by: UUID | None = None

    created_at: datetime
    updated_at: datetime
