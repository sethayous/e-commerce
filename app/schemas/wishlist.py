from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.schemas.product import ProductListItem, StoreVendorResponse


class WishlistProductResponse(ProductListItem):
    model_config = ConfigDict(from_attributes=True)

    is_active: bool
    vendor: StoreVendorResponse


class WishlistItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    product_id: UUID
    product: WishlistProductResponse
    created_at: datetime


class WishlistIdsResponse(BaseModel):
    product_ids: list[UUID]
