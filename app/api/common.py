"""Shared API-layer helpers."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar

from pydantic import BaseModel

from app.core.exceptions.http import ForbiddenException
from app.models.auth.user import User
from app.models.catalog.product_variant import ProductVariant
from app.models.enums.user import UserRole

SchemaT = TypeVar("SchemaT", bound=BaseModel)


def paginated_payload(page: Mapping[str, Any], schema: type[SchemaT]) -> dict[str, Any]:
    """Convert a repository PageResult into a typed API payload."""
    return {
        "items": [schema.model_validate(item) for item in page["items"]],
        "total": page["total"],
        "page": page["page"],
        "page_size": page["page_size"],
        "pages": page["pages"],
    }


def ensure_variant_manager(actor: User, variant: ProductVariant) -> None:
    """Allow admins or the owning vendor to manage a variant."""
    if actor.role in {UserRole.ADMIN, UserRole.SUPER_ADMIN}:
        return
    if actor.role == UserRole.VENDOR and variant.product.vendor_id == actor.id:
        return
    raise ForbiddenException("You do not have permission to manage this variant")
