"""Address persistence queries."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth.address import Address
from app.repositories.base import BaseRepository


class AddressRepository(BaseRepository[Address]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(Address, db)

    async def get_for_user(self, address_id: UUID, user_id: UUID) -> Address | None:
        result = await self._db.execute(
            select(Address).where(
                Address.id == address_id,
                Address.user_id == user_id,
            )
        )
        return result.scalar_one_or_none()

    async def list_for_user(self, user_id: UUID) -> list[Address]:
        result = await self._db.execute(
            select(Address)
            .where(Address.user_id == user_id)
            .order_by(Address.is_default.desc(), Address.created_at.desc())
        )
        return list(result.scalars().all())

    async def get_default_for_user(self, user_id: UUID) -> Address | None:
        result = await self._db.execute(
            select(Address).where(
                Address.user_id == user_id,
                Address.is_default.is_(True),
            )
        )
        return result.scalar_one_or_none()

    async def clear_default_for_user(
        self,
        user_id: UUID,
        *,
        exclude_address_id: UUID | None = None,
    ) -> None:
        stmt = update(Address).where(
            Address.user_id == user_id,
            Address.is_default.is_(True),
        )
        if exclude_address_id is not None:
            stmt = stmt.where(Address.id != exclude_address_id)

        await self._db.execute(stmt.values(is_default=False))
        await self._db.flush()
