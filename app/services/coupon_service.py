"""Coupon validation and discount calculation service."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions.http import ValidationException
from app.models.marketing.coupon import Coupon


class CouponService:
    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def calculate_discount(self, code: str, subtotal: Decimal) -> Decimal:
        """
        Validate coupon code and return the discount amount.
        Raises ValidationException on invalid / expired / exhausted coupons.
        """
        result = await self._db.execute(
            select(Coupon).where(Coupon.code == code.upper(), Coupon.is_active)
        )
        coupon = result.scalar_one_or_none()

        if not coupon:
            raise ValidationException(f"Coupon code '{code}' is not valid")

        now = datetime.now(UTC)
        if coupon.expires_at and coupon.expires_at < now:
            raise ValidationException(f"Coupon '{code}' has expired")

        if coupon.max_uses and coupon.current_uses >= coupon.max_uses:
            raise ValidationException(f"Coupon '{code}' has reached its usage limit")

        if subtotal < coupon.minimum_order_amount:
            raise ValidationException(
                f"Minimum order amount of ${coupon.minimum_order_amount} required for this coupon"
            )

        if coupon.discount_type == "percentage":
            discount = (subtotal * coupon.discount_value / 100).quantize(
                Decimal("0.01")
            )
        else:  # fixed
            discount = min(coupon.discount_value, subtotal)

        # Increment usage count
        coupon.current_uses += 1
        self._db.add(coupon)
        await self._db.flush()

        return discount

    async def validate_only(self, code: str, subtotal: Decimal) -> dict:
        """Check a coupon without incrementing usage (used in cart preview)."""
        try:
            discount = await self.calculate_discount(code, subtotal)
            # Rollback the usage increment
            await self._db.rollback()
            return {"valid": True, "discount": float(discount)}
        except ValidationException as e:
            return {"valid": False, "error": str(e.detail.get("message", ""))}
