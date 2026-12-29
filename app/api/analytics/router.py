"""Behavior-event ingestion and administrative analytics endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config.settings import settings
from app.core.database.session import get_db
from app.core.security.client_ip import resolve_client_ip
from app.core.security.dependencies import AdminUser, CurrentUser
from app.core.security.route_rate_limit import enforce_route_rate_limit
from app.schemas.analytics import BehaviorEventCreateRequest
from app.services.analytics_service import AnalyticsService

router = APIRouter(prefix="/analytics", tags=["Analytics"])

_IP_EVENT_LIMIT = (120, 60)
_SESSION_EVENT_LIMIT = (60, 60)
_USER_EVENT_LIMIT = (120, 60)


def _ip_key(request: Request) -> str:
    return resolve_client_ip(request, settings.TRUSTED_PROXIES)


async def _enforce_ingest_limits(
    request: Request,
    payload: BehaviorEventCreateRequest,
    *,
    user_id=None,
) -> None:
    ip = _ip_key(request)
    if user_id is not None:
        await enforce_route_rate_limit(
            f"analytics:user:{user_id}",
            _USER_EVENT_LIMIT[0],
            _USER_EVENT_LIMIT[1],
        )
    await enforce_route_rate_limit(
        f"analytics:ip:{ip}",
        _IP_EVENT_LIMIT[0],
        _IP_EVENT_LIMIT[1],
    )
    if payload.session_id:
        await enforce_route_rate_limit(
            f"analytics:session:{payload.session_id}",
            _SESSION_EVENT_LIMIT[0],
            _SESSION_EVENT_LIMIT[1],
        )


@router.post("/events", status_code=status.HTTP_202_ACCEPTED)
async def track_anonymous_event(
    payload: BehaviorEventCreateRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    await _enforce_ingest_limits(request, payload)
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
    request: Request,
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db),
):
    await _enforce_ingest_limits(request, payload, user_id=current_user.id)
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
    days: int = Query(default=30, ge=1, le=366),
    db: AsyncSession = Depends(get_db),
):
    return await AnalyticsService(db).get_customer_metrics(days)
