"""Coupon redemption persistence queries."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.marketing.coupon_redemption import CouponRedemption


class CouponRedemptionRepository:
    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def count_for_user(self, coupon_id: UUID, user_id: UUID) -> int:
        result = await self._db.execute(
            select(func.count(CouponRedemption.id)).where(
                CouponRedemption.coupon_id == coupon_id,
                CouponRedemption.user_id == user_id,
            )
        )
        return int(result.scalar_one() or 0)

    async def get_by_order_id(self, order_id: UUID) -> CouponRedemption | None:
        result = await self._db.execute(
            select(CouponRedemption).where(CouponRedemption.order_id == order_id)
        )
        return result.scalar_one_or_none()

    async def create(
        self,
        *,
        coupon_id: UUID,
        user_id: UUID,
        order_id: UUID,
    ) -> CouponRedemption:
        redemption = CouponRedemption(
            coupon_id=coupon_id,
            user_id=user_id,
            order_id=order_id,
        )
        self._db.add(redemption)
        await self._db.flush()
        return redemption

    async def delete_for_order(self, order_id: UUID) -> bool:
        result = await self._db.execute(
            delete(CouponRedemption).where(CouponRedemption.order_id == order_id)
        )
        await self._db.flush()
        return bool((result.rowcount or 0) > 0)
