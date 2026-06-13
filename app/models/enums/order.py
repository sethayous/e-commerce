from __future__ import annotations

from enum import StrEnum

# ═════════════════════════════════════════════════════════════════════════════
# ORDER ENUMS
# ═════════════════════════════════════════════════════════════════════════════


class OrderStatus(StrEnum):
    PENDING = "pending"
    CONFIRMED = "confirmed"
    PROCESSING = "processing"
    SHIPPED = "shipped"
    DELIVERED = "delivered"
    CANCELLED = "cancelled"
    REFUNDED = "refunded"
