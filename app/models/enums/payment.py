from __future__ import annotations

from enum import StrEnum

# ═════════════════════════════════════════════════════════════════════════════
# PAYMENTS ENUMS
# ═════════════════════════════════════════════════════════════════════════════


class PaymentStatus(StrEnum):
    PENDING = "pending"
    PROCESSING = "processing"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    REFUNDED = "refunded"
    PARTIALLY_REFUNDED = "partially_refunded"


class PaymentProvider(StrEnum):
    STRIPE = "stripe"
    PAYPAL = "paypal"
    ABA_PAYWAY = "aba_payway"
    KHQR = "khqr"
    COD = "cod"
