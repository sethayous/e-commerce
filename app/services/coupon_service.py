"""Coupon lifecycle, validation, and discount calculation."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions.http import (
    ConflictException,
    NotFoundException,
    ValidationException,
)
from app.models.marketing.coupon import Coupon
from app.repositories.coupon_redemption_repository import CouponRedemptionRepository
from app.repositories.coupon_repository import CouponRepository
from app.schemas.coupon import (
    CouponCreateRequest,
    CouponDiscountType,
    CouponUpdateRequest,
)
from app.services.common import money


class CouponService:
    """Validate coupon rules without mutating unrelated transaction state."""

    def __init__(self, db: AsyncSession) -> None:
        self._coupons = CouponRepository(db)
        self._redemptions = CouponRedemptionRepository(db)

    async def get_valid_coupon(
        self,
        code: str,
        *,
        subtotal: Decimal | None = None,
        for_update: bool = False,
        user_id: UUID | None = None,
    ) -> Coupon:
        coupon = await self._coupons.get_by_code(
            code,
            active_only=True,
            now=datetime.now(UTC),
            for_update=for_update,
        )
        if coupon is None:
            raise ValidationException(f"Coupon code '{code}' is invalid or unavailable")

        if subtotal is not None and subtotal < coupon.minimum_order_amount:
            raise ValidationException(
                f"Minimum order amount of {coupon.minimum_order_amount} is required"
            )
        if user_id is not None and coupon.usage_limit_per_user is not None:
            used = await self._redemptions.count_for_user(coupon.id, user_id)
            if used >= coupon.usage_limit_per_user:
                raise ValidationException(
                    f"Coupon code '{coupon.code}' has reached its usage limit for this customer"
                )
        self._validate_discount_value(coupon.discount_type, coupon.discount_value)
        return coupon

    async def calculate_discount(
        self,
        code: str,
        subtotal: Decimal,
        *,
        consume: bool = False,
        user_id: UUID | None = None,
    ) -> Decimal:
        if subtotal < 0:
            raise ValidationException("Subtotal cannot be negative")

        coupon = await self.get_valid_coupon(
            code,
            subtotal=subtotal,
            for_update=consume,
            user_id=user_id,
        )
        discount = self.calculate_coupon_discount(coupon, subtotal)

        if consume:
            consumed = await self._coupons.increment_usage(coupon.id)
            if not consumed:
                raise ValidationException(
                    f"Coupon code '{code}' became unavailable during checkout"
                )
        return discount

    def calculate_coupon_discount(
        self,
        coupon: Coupon,
        subtotal: Decimal,
    ) -> Decimal:
        if coupon.discount_type == CouponDiscountType.PERCENTAGE:
            discount = subtotal * coupon.discount_value / Decimal("100")
        elif coupon.discount_type == CouponDiscountType.FIXED:
            discount = coupon.discount_value
        else:
            raise ValidationException(
                f"Unsupported coupon discount type: {coupon.discount_type}"
            )
        return min(money(discount), money(subtotal))

    async def validate_only(self, code: str, subtotal: Decimal) -> dict:
        try:
            discount = await self.calculate_discount(
                code,
                subtotal,
                consume=False,
            )
            return {"valid": True, "discount": float(discount)}
        except ValidationException as exc:
            message = getattr(exc, "detail", None)
            if isinstance(message, dict):
                message = message.get("message")
            return {"valid": False, "error": str(message or exc)}

    async def create(
        self,
        payload: CouponCreateRequest,
        *,
        created_by: UUID | None = None,
    ) -> Coupon:
        code = payload.code.strip().upper()
        if await self._coupons.code_exists(code):
            raise ConflictException(f"Coupon code '{code}' already exists")

        self._validate_dates(payload.starts_at, payload.expires_at)
        self._validate_discount_value(
            payload.discount_type,
            payload.discount_value,
        )

        return await self._coupons.create(
            **payload.model_dump(exclude={"code"}),
            code=code,
            discount_type=payload.discount_type.value,
            created_by=created_by,
            updated_by=created_by,
        )

    async def update(
        self,
        coupon_id: UUID,
        payload: CouponUpdateRequest,
        *,
        updated_by: UUID | None = None,
    ) -> Coupon:
        coupon = await self._coupons.get_or_raise(coupon_id)
        values = payload.model_dump(exclude_unset=True)
        if not values:
            raise ValidationException("At least one coupon field must be provided")

        if "code" in values:
            code = values["code"].strip().upper()
            if await self._coupons.code_exists(code, exclude_id=coupon_id):
                raise ConflictException(f"Coupon code '{code}' already exists")
            values["code"] = code

        starts_at = values.get("starts_at", coupon.starts_at)
        expires_at = values.get("expires_at", coupon.expires_at)
        self._validate_dates(starts_at, expires_at)

        discount_type = values.get("discount_type", coupon.discount_type)
        discount_value = values.get("discount_value", coupon.discount_value)
        self._validate_discount_value(discount_type, discount_value)
        if isinstance(discount_type, CouponDiscountType):
            values["discount_type"] = discount_type.value

        values["updated_by"] = updated_by
        return await self._coupons.update(coupon, values)

    async def deactivate(
        self, coupon_id: UUID, *, updated_by: UUID | None = None
    ) -> Coupon:
        coupon = await self._coupons.get_by_id(coupon_id)
        if coupon is None:
            raise NotFoundException("Coupon", coupon_id)
        return await self._coupons.update(
            coupon,
            is_active=False,
            updated_by=updated_by,
        )

    async def list_coupons(
        self, *, limit: int = 100, include_inactive: bool = False
    ) -> list[Coupon]:
        if include_inactive:
            return await self._coupons.list_for_admin(limit=limit)
        return await self._coupons.list_active(limit=limit)

    async def list_active(self, *, limit: int = 100) -> list[Coupon]:
        return await self.list_coupons(limit=limit, include_inactive=False)

    @staticmethod
    def _validate_dates(
        starts_at: datetime | None,
        expires_at: datetime | None,
    ) -> None:
        if starts_at is not None and expires_at is not None and expires_at <= starts_at:
            raise ValidationException("expires_at must be later than starts_at")

    @staticmethod
    def _validate_discount_value(
        discount_type: str | CouponDiscountType,
        discount_value: Decimal,
    ) -> None:
        kind = (
            discount_type.value
            if isinstance(discount_type, CouponDiscountType)
            else str(discount_type)
        )
        if discount_value <= 0:
            raise ValidationException("discount_value must be greater than zero")
        if kind == CouponDiscountType.PERCENTAGE and discount_value > 100:
            raise ValidationException("Percentage discount cannot exceed 100")
        if kind not in {
            CouponDiscountType.PERCENTAGE,
            CouponDiscountType.FIXED,
        }:
            raise ValidationException(f"Unsupported discount type: {kind}")
