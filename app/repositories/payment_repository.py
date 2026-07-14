"""Payment persistence queries."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.enums.payment import PaymentProvider, PaymentStatus
from app.models.payments.payment import Payment
from app.repositories.base import BaseRepository, PageResult


class PaymentRepository(BaseRepository[Payment]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(Payment, db)

    async def get_by_order_id(
        self,
        order_id: UUID,
        *,
        for_update: bool = False,
    ) -> Payment | None:
        stmt = (
            select(Payment)
            .where(Payment.order_id == order_id)
            .options(selectinload(Payment.order))
        )
        if for_update:
            stmt = stmt.with_for_update()

        result = await self._db.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_provider_payment_id(
        self,
        provider: PaymentProvider,
        provider_payment_id: str,
    ) -> Payment | None:
        result = await self._db.execute(
            select(Payment)
            .where(
                Payment.provider == provider,
                Payment.provider_payment_id == provider_payment_id.strip(),
            )
            .options(selectinload(Payment.order))
        )
        return result.scalar_one_or_none()

    async def list_by_status(
        self,
        status: PaymentStatus,
        *,
        page: int = 1,
        page_size: int = 20,
    ) -> PageResult[Payment]:
        return await self.paginate(
            page=page,
            page_size=page_size,
            filters=[Payment.status == status],
            order_by=Payment.created_at.desc(),
            options=[selectinload(Payment.order)],
        )
