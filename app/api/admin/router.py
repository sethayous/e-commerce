"""Administrative account management and platform reporting."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.common import paginated_payload
from app.api.contracts import (
    CreateVendorRequest,
    PlatformMetricsResponse,
    StoreDetailResponse,
    StoreSummaryResponse,
    VendorStatusRequest,
)
from app.core.database.session import get_db
from app.core.security.dependencies import AdminUser
from app.schemas.common import PaginatedResponse
from app.schemas.user import UserResponse
from app.services.admin_service import AdminService

router = APIRouter(prefix="/admin", tags=["Admin"])


@router.post(
    "/vendors", response_model=UserResponse, status_code=status.HTTP_201_CREATED
)
async def create_vendor(
    payload: CreateVendorRequest,
    current_user: AdminUser,
    db: AsyncSession = Depends(get_db),
):
    return await AdminService(db).create_vendor(**payload.model_dump())


@router.get("/vendors", response_model=PaginatedResponse[UserResponse])
async def list_vendors(
    current_user: AdminUser,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    active_only: bool = Query(default=False),
    search: str | None = Query(default=None, max_length=200),
    db: AsyncSession = Depends(get_db),
):
    result = await AdminService(db).list_vendors(
        page=page,
        page_size=page_size,
        active_only=active_only,
        search=search,
    )
    return paginated_payload(result, UserResponse)


@router.patch("/vendors/{vendor_id}/status", response_model=UserResponse)
async def update_vendor_status(
    vendor_id: UUID,
    payload: VendorStatusRequest,
    current_user: AdminUser,
    db: AsyncSession = Depends(get_db),
):
    return await AdminService(db).set_vendor_active(vendor_id, payload.is_active)


@router.get("/customers", response_model=PaginatedResponse[UserResponse])
async def list_customers(
    current_user: AdminUser,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    active_only: bool = Query(default=False),
    search: str | None = Query(default=None, max_length=200),
    db: AsyncSession = Depends(get_db),
):
    result = await AdminService(db).list_customers(
        page=page,
        page_size=page_size,
        active_only=active_only,
        search=search,
    )
    return paginated_payload(result, UserResponse)


@router.patch("/customers/{customer_id}/status", response_model=UserResponse)
async def update_customer_status(
    customer_id: UUID,
    payload: VendorStatusRequest,
    current_user: AdminUser,
    db: AsyncSession = Depends(get_db),
):
    return await AdminService(db).set_customer_active(customer_id, payload.is_active)


@router.get("/platform", response_model=PlatformMetricsResponse)
async def platform_metrics(current_user: AdminUser, db: AsyncSession = Depends(get_db)):
    return await AdminService(db).platform_metrics()


@router.get(
    "/dashboard", response_model=PlatformMetricsResponse, include_in_schema=False
)
async def platform_metrics_legacy(
    current_user: AdminUser, db: AsyncSession = Depends(get_db)
):
    return await AdminService(db).platform_metrics()


@router.get("/reports/stores", response_model=list[StoreSummaryResponse])
async def stores_report(
    current_user: AdminUser,
    days: int = Query(default=30, ge=1, le=365),
    db: AsyncSession = Depends(get_db),
):
    return await AdminService(db).store_summaries(days=days)


@router.get("/reports/stores/{vendor_id}", response_model=StoreDetailResponse)
async def store_detail(
    vendor_id: UUID,
    current_user: AdminUser,
    days: int = Query(default=30, ge=1, le=365),
    db: AsyncSession = Depends(get_db),
):
    return await AdminService(db).store_detail(vendor_id, days=days)
