"""Behavior-event persistence queries for analytics workloads."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.analytics.behavior_event import BehaviorEvent
from app.models.enums.analytics import EventType
from app.repositories.base import BaseRepository, PageResult


class BehaviorEventRepository(BaseRepository[BehaviorEvent]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(BehaviorEvent, db)

    async def list_for_user(
        self,
        user_id: UUID,
        *,
        page: int = 1,
        page_size: int = 100,
        event_type: EventType | None = None,
        start_at: datetime | None = None,
        end_at: datetime | None = None,
    ) -> PageResult[BehaviorEvent]:
        filters = [BehaviorEvent.user_id == user_id]
        if event_type is not None:
            filters.append(BehaviorEvent.event_type == event_type)
        if start_at is not None:
            filters.append(BehaviorEvent.created_at >= start_at)
        if end_at is not None:
            filters.append(BehaviorEvent.created_at < end_at)

        return await self.paginate(
            page=page,
            page_size=page_size,
            filters=filters,
            order_by=BehaviorEvent.created_at.desc(),
            options=[selectinload(BehaviorEvent.product)],
        )

    async def list_for_product(
        self,
        product_id: UUID,
        *,
        page: int = 1,
        page_size: int = 100,
        event_type: EventType | None = None,
    ) -> PageResult[BehaviorEvent]:
        filters = [BehaviorEvent.product_id == product_id]
        if event_type is not None:
            filters.append(BehaviorEvent.event_type == event_type)

        return await self.paginate(
            page=page,
            page_size=page_size,
            filters=filters,
            order_by=BehaviorEvent.created_at.desc(),
        )

    async def list_for_session(
        self,
        session_id: str,
        *,
        limit: int = 500,
    ) -> list[BehaviorEvent]:
        result = await self._db.execute(
            select(BehaviorEvent)
            .where(BehaviorEvent.session_id == session_id.strip())
            .order_by(BehaviorEvent.created_at.asc())
            .limit(limit)
        )
        return list(result.scalars().all())

    async def recent_product_ids_for_user(
        self,
        user_id: UUID,
        *,
        limit: int = 100,
    ) -> list[UUID]:
        result = await self._db.execute(
            select(BehaviorEvent.product_id)
            .where(
                BehaviorEvent.user_id == user_id,
                BehaviorEvent.product_id.is_not(None),
            )
            .order_by(BehaviorEvent.created_at.desc())
            .limit(limit)
        )

        seen: set[UUID] = set()
        product_ids: list[UUID] = []
        for product_id in result.scalars():
            if product_id is not None and product_id not in seen:
                seen.add(product_id)
                product_ids.append(product_id)
        return product_ids
