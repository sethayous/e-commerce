"""Shared, persistence-agnostic ML data records."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass(frozen=True, slots=True)
class InteractionRecord:
    user_id: str
    product_id: str
    event_type: str
    created_at: datetime
    count: int = 1


@dataclass(frozen=True, slots=True)
class ProductRecord:
    product_id: str
    category_id: str
    name: str
    attributes: dict[str, Any] = field(default_factory=dict)
    is_featured: bool = False
    average_rating: float = 0.0
