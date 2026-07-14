"""Behavior-event ingestion and administrative analytics endpoints."""

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database.session import get_db
from app.core.security.dependencies import AdminUser, CurrentUser
from app.schemas.analytics import BehaviorEventCreateRequest
from app.services.analytics_service import AnalyticsService

router = APIRouter(prefix="/analytics", tags=["Analytics"])


@router.post("/events", status_code=status.HTTP_202_ACCEPTED)
async def track_anonymous_event(
    payload: BehaviorEventCreateRequest, db: AsyncSession = Depends(get_db)
):
    await AnalyticsService(db).track(
        payload.event_type,
        product_id=payload.product_id,
        session_id=payload.session_id,
        metadata=payload.event_data,
    )
    return {"tracked": True}


@router.post("/events/me", status_code=status.HTTP_202_ACCEPTED)
async def track_authenticated_event(
    payload: BehaviorEventCreateRequest,
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db),
):
    await AnalyticsService(db).track(
        payload.event_type,
        user_id=current_user.id,
        product_id=payload.product_id,
        session_id=payload.session_id,
        metadata=payload.event_data,
    )
    return {"tracked": True}


@router.get("/revenue")
async def revenue_summary(
    current_user: AdminUser,
    days: int = Query(default=30, ge=1, le=365),
    db: AsyncSession = Depends(get_db),
):
    return await AnalyticsService(db).get_revenue_summary(days)


@router.get("/top-products")
async def top_products(
    current_user: AdminUser,
    days: int = Query(default=30, ge=1, le=365),
    limit: int = Query(default=10, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    return await AnalyticsService(db).get_top_products(days, limit)


@router.get("/funnel")
async def funnel(
    current_user: AdminUser,
    days: int = Query(default=7, ge=1, le=365),
    db: AsyncSession = Depends(get_db),
):
    return await AnalyticsService(db).get_funnel_metrics(days)


@router.get("/customers")
async def customer_metrics(
    current_user: AdminUser,
    days: int = Query(default=30, ge=1, le=365),
    db: AsyncSession = Depends(get_db),
):
    return await AnalyticsService(db).get_customer_metrics(days)
