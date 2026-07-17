"""Coupon validation and administrative coupon management."""

from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.contracts import CouponCodeRequest
from app.core.database.session import get_db
from app.core.security.dependencies import AdminUser
from app.schemas.coupon import (
    CouponCreateRequest,
    CouponPublicResponse,
    CouponResponse,
    CouponUpdateRequest,
)
from app.services.coupon_service import CouponService

router = APIRouter(prefix="/coupons", tags=["Coupons"])


@router.post("/validate")
async def validate_coupon(
    payload: CouponCodeRequest,
    subtotal: Decimal = Query(ge=0),
    db: AsyncSession = Depends(get_db),
):
    return await CouponService(db).validate_only(payload.code, subtotal)


@router.get("/active", response_model=list[CouponPublicResponse])
async def list_active_coupons(
    limit: int = Query(default=100, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
):
    return await CouponService(db).list_active(limit=limit)


@router.get("", response_model=list[CouponResponse])
async def list_coupons(
    current_user: AdminUser,
    limit: int = Query(default=100, ge=1, le=500),
    include_inactive: bool = Query(default=True),
    db: AsyncSession = Depends(get_db),
):
    return await CouponService(db).list_coupons(
        limit=limit, include_inactive=include_inactive
    )


@router.post("", response_model=CouponResponse, status_code=status.HTTP_201_CREATED)
async def create_coupon(
    payload: CouponCreateRequest,
    current_user: AdminUser,
    db: AsyncSession = Depends(get_db),
):
    return await CouponService(db).create(payload, created_by=current_user.id)


@router.patch("/{coupon_id}", response_model=CouponResponse)
async def update_coupon(
    coupon_id: UUID,
    payload: CouponUpdateRequest,
    current_user: AdminUser,
    db: AsyncSession = Depends(get_db),
):
    return await CouponService(db).update(
        coupon_id, payload, updated_by=current_user.id
    )


@router.delete("/{coupon_id}", response_model=CouponResponse)
async def deactivate_coupon(
    coupon_id: UUID, current_user: AdminUser, db: AsyncSession = Depends(get_db)
):
    return await CouponService(db).deactivate(coupon_id, updated_by=current_user.id)
