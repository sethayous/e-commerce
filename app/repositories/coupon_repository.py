"""Coupon persistence queries."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, cast
from uuid import UUID

from sqlalchemy import func, or_, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.marketing.coupon import Coupon
from app.repositories.base import BaseRepository


class CouponRepository(BaseRepository[Coupon]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(Coupon, db)

    async def get_by_code(
        self,
        code: str,
        *,
        active_only: bool = False,
        now: datetime | None = None,
        for_update: bool = False,
    ) -> Coupon | None:
        current_time = now or datetime.now(timezone.utc)
        stmt = select(Coupon).where(func.upper(Coupon.code) == code.strip().upper())

        if active_only:
            stmt = stmt.where(
                Coupon.is_active.is_(True),
                or_(Coupon.starts_at.is_(None), Coupon.starts_at <= current_time),
                or_(Coupon.expires_at.is_(None), Coupon.expires_at > current_time),
                or_(Coupon.max_uses.is_(None), Coupon.current_uses < Coupon.max_uses),
            )
        if for_update:
            stmt = stmt.with_for_update()

        result = await self._db.execute(stmt)
        return result.scalar_one_or_none()

    async def code_exists(
        self,
        code: str,
        *,
        exclude_id: UUID | None = None,
    ) -> bool:
        filters = [func.upper(Coupon.code) == code.strip().upper()]
        if exclude_id is not None:
            filters.append(Coupon.id != exclude_id)
        return await self.exists(filters)

    async def list_for_admin(self, *, limit: int = 100) -> list[Coupon]:
        return await self.get_all(
            order_by=Coupon.created_at.desc(),
            limit=limit,
        )

    async def list_active(
        self,
        *,
        now: datetime | None = None,
        limit: int = 100,
    ) -> list[Coupon]:
        current_time = now or datetime.now(timezone.utc)
        return await self.get_all(
            filters=[
                Coupon.is_active.is_(True),
                or_(Coupon.starts_at.is_(None), Coupon.starts_at <= current_time),
                or_(Coupon.expires_at.is_(None), Coupon.expires_at > current_time),
                or_(Coupon.max_uses.is_(None), Coupon.current_uses < Coupon.max_uses),
            ],
            order_by=Coupon.created_at.desc(),
            limit=limit,
        )

    async def decrement_usage(self, coupon_id: UUID) -> bool:
        """Release one confirmed redemption without letting usage go negative."""
        result = await self._db.execute(
            update(Coupon)
            .where(Coupon.id == coupon_id, Coupon.current_uses > 0)
            .values(current_uses=Coupon.current_uses - 1)
        )
        await self._db.flush()
        return bool(cast(CursorResult[Any], result).rowcount)

    async def increment_usage(
        self,
        coupon_id: UUID,
        *,
        now: datetime | None = None,
    ) -> bool:
        current_time = now or datetime.now(timezone.utc)
        result = await self._db.execute(
            update(Coupon)
            .where(
                Coupon.id == coupon_id,
                Coupon.is_active.is_(True),
                or_(Coupon.starts_at.is_(None), Coupon.starts_at <= current_time),
                or_(Coupon.expires_at.is_(None), Coupon.expires_at > current_time),
                or_(Coupon.max_uses.is_(None), Coupon.current_uses < Coupon.max_uses),
            )
            .values(current_uses=Coupon.current_uses + 1)
        )
        await self._db.flush()
        return bool(cast(CursorResult[Any], result).rowcount)
