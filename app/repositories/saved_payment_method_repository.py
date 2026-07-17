"""Saved payment method persistence queries."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.payments.saved_payment_method import SavedPaymentMethod
from app.repositories.base import BaseRepository


class SavedPaymentMethodRepository(BaseRepository[SavedPaymentMethod]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(SavedPaymentMethod, db)

    async def list_for_user(self, user_id: UUID) -> list[SavedPaymentMethod]:
        result = await self._db.execute(
            select(SavedPaymentMethod)
            .where(SavedPaymentMethod.user_id == user_id)
            .order_by(
                SavedPaymentMethod.is_default.desc(),
                SavedPaymentMethod.created_at.desc(),
            )
        )
        return list(result.scalars().all())

    async def get_for_user(
        self,
        payment_method_id: UUID,
        user_id: UUID,
        *,
        for_update: bool = False,
    ) -> SavedPaymentMethod | None:
        stmt = select(SavedPaymentMethod).where(
            SavedPaymentMethod.id == payment_method_id,
            SavedPaymentMethod.user_id == user_id,
        )
        if for_update:
            stmt = stmt.with_for_update()
        result = await self._db.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_provider_reference(
        self,
        user_id: UUID,
        provider: str,
        provider_payment_method_id: str,
    ) -> SavedPaymentMethod | None:
        result = await self._db.execute(
            select(SavedPaymentMethod).where(
                SavedPaymentMethod.user_id == user_id,
                SavedPaymentMethod.provider == provider,
                SavedPaymentMethod.provider_payment_method_id
                == provider_payment_method_id,
            )
        )
        return result.scalar_one_or_none()

    async def clear_default_for_user(
        self,
        user_id: UUID,
        *,
        exclude_payment_method_id: UUID | None = None,
    ) -> None:
        stmt = update(SavedPaymentMethod).where(
            SavedPaymentMethod.user_id == user_id,
            SavedPaymentMethod.is_default.is_(True),
        )
        if exclude_payment_method_id is not None:
            stmt = stmt.where(SavedPaymentMethod.id != exclude_payment_method_id)
        await self._db.execute(stmt.values(is_default=False))
        await self._db.flush()
