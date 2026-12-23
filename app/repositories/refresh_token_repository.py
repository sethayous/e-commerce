"""Refresh-token persistence queries."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, cast
from uuid import UUID

from sqlalchemy import delete, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth.refresh_token import RefreshToken
from app.repositories.base import BaseRepository


class RefreshTokenRepository(BaseRepository[RefreshToken]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(RefreshToken, db)

    async def get_by_hash(
        self,
        token_hash: str,
        *,
        active_only: bool = False,
        now: datetime | None = None,
        for_update: bool = False,
    ) -> RefreshToken | None:
        stmt = select(RefreshToken).where(RefreshToken.token_hash == token_hash)
        if active_only:
            current_time = now or datetime.now(timezone.utc)
            stmt = stmt.where(
                RefreshToken.revoked.is_(False),
                RefreshToken.expires_at > current_time,
            )
        if for_update:
            stmt = stmt.with_for_update()

        result = await self._db.execute(stmt)
        return result.scalar_one_or_none()

    async def list_active_for_user(
        self,
        user_id: UUID,
        *,
        now: datetime | None = None,
    ) -> list[RefreshToken]:
        current_time = now or datetime.now(timezone.utc)
        result = await self._db.execute(
            select(RefreshToken)
            .where(
                RefreshToken.user_id == user_id,
                RefreshToken.revoked.is_(False),
                RefreshToken.expires_at > current_time,
            )
            .order_by(RefreshToken.created_at.desc())
        )
        return list(result.scalars().all())

    async def revoke(self, token_id: UUID) -> bool:
        result = await self._db.execute(
            update(RefreshToken)
            .where(
                RefreshToken.id == token_id,
                RefreshToken.revoked.is_(False),
            )
            .values(revoked=True)
        )
        await self._db.flush()
        return bool(cast(CursorResult[Any], result).rowcount)

    async def revoke_family(
        self,
        family_id: UUID,
        *,
        user_id: UUID | None = None,
    ) -> int:
        stmt = update(RefreshToken).where(
            RefreshToken.family_id == family_id,
            RefreshToken.revoked.is_(False),
        )
        if user_id is not None:
            stmt = stmt.where(RefreshToken.user_id == user_id)
        result = await self._db.execute(stmt.values(revoked=True))
        await self._db.flush()
        return int(cast(CursorResult[Any], result).rowcount or 0)

    async def revoke_all_for_user(self, user_id: UUID) -> int:
        result = await self._db.execute(
            update(RefreshToken)
            .where(
                RefreshToken.user_id == user_id,
                RefreshToken.revoked.is_(False),
            )
            .values(revoked=True)
        )
        await self._db.flush()
        return int(cast(CursorResult[Any], result).rowcount or 0)

    async def delete_expired(self, *, now: datetime | None = None) -> int:
        current_time = now or datetime.now(timezone.utc)
        result = await self._db.execute(
            delete(RefreshToken).where(RefreshToken.expires_at <= current_time)
        )
        await self._db.flush()
        return int(cast(CursorResult[Any], result).rowcount or 0)
