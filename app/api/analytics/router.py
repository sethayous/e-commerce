"""Analytics event ingestion API (client-side tracking)."""

from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database.session import get_db
from app.models.enums.analytics import EventType
from app.services.analytics_service import AnalyticsService

router = APIRouter(prefix="/analytics", tags=["Analytics"])


@router.post(
    "/events", status_code=status.HTTP_204_NO_CONTENT, summary="Track a behavior event"
)
async def track_event(
    event_type: str,
    product_id: Optional[UUID] = None,
    session_id: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
):
    try:
        etype = EventType(event_type)
    except ValueError:
        return
    await AnalyticsService(db).track(
        etype, product_id=product_id, session_id=session_id
    )
