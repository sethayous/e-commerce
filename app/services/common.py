"""Shared service-layer helpers."""

from __future__ import annotations

import re
import unicodedata
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

MONEY_QUANTUM = Decimal("0.01")


def slugify(value: str) -> str:
    """Return a lowercase ASCII slug suitable for unique URL identifiers."""
    normalized = unicodedata.normalize("NFKD", value)
    ascii_value = normalized.encode("ascii", "ignore").decode("ascii")
    cleaned = re.sub(r"[^\w\s-]", "", ascii_value.lower())
    return re.sub(r"[\s_-]+", "-", cleaned).strip("-")


def money(value: Decimal | int | str) -> Decimal:
    """Normalize a numeric value to two decimal places."""
    return Decimal(value).quantize(MONEY_QUANTUM, rounding=ROUND_HALF_UP)


def actor_id(actor: Any) -> Any:
    """Return an actor identifier without coupling services to a request type."""
    return getattr(actor, "id", None)


def actor_role(actor: Any) -> Any:
    """Return an actor role without coupling services to a request type."""
    return getattr(actor, "role", None)
