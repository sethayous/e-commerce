"""Persistence operations for mobile push-notification devices."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.notifications.push_device import PushNotificationDevice
from app.repositories.base import BaseRepository


class PushNotificationRepository(BaseRepository[PushNotificationDevice]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(PushNotificationDevice, db)

    async def get_by_token_hash(
        self, token_hash: str, *, for_update: bool = False
    ) -> PushNotificationDevice | None:
        stmt = select(PushNotificationDevice).where(
            PushNotificationDevice.token_hash == token_hash
        )
        if for_update:
            stmt = stmt.with_for_update()
        result = await self._db.execute(stmt)
        return result.scalar_one_or_none()

    async def list_active_tokens(self, user_id: UUID) -> list[str]:
        result = await self._db.execute(
            select(PushNotificationDevice.token)
            .where(
                PushNotificationDevice.user_id == user_id,
                PushNotificationDevice.is_active.is_(True),
            )
            .order_by(PushNotificationDevice.last_seen_at.desc())
            .limit(500)
        )
        return list(result.scalars().all())

    async def deactivate(self, user_id: UUID, token_hash: str) -> bool:
        result = await self._db.execute(
            update(PushNotificationDevice)
            .where(
                PushNotificationDevice.user_id == user_id,
                PushNotificationDevice.token_hash == token_hash,
                PushNotificationDevice.is_active.is_(True),
            )
            .values(is_active=False)
            .returning(PushNotificationDevice.id)
        )
        await self._db.flush()
        return result.scalar_one_or_none() is not None
