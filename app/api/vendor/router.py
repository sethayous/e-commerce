"""Vendor-owned dashboard, order, product, and CSV-report endpoints."""

from __future__ import annotations

import csv
import io
from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.contracts import (
    DailyRevenueResponse,
    MonthlyRevenueResponse,
    OrderStatusRequest,
    VendorDashboardResponse,
    VendorOrderResponse,
    VendorOrderStatusUpdateResponse,
    VendorProductDetailResponse,
    VendorProductResponse,
)
from app.core.database.session import get_db
from app.core.exceptions.http import ForbiddenException
from app.core.security.dependencies import VendorUser
from app.models.enums.order import OrderStatus
from app.models.enums.user import UserRole
from app.schemas.common import PaginatedResponse
from app.services.product_service import ProductService
from app.services.vendor_service import VendorService

router = APIRouter(prefix="/vendor", tags=["Vendor"])


@router.get("/dashboard", response_model=VendorDashboardResponse)
async def dashboard(current_user: VendorUser, db: AsyncSession = Depends(get_db)):
    return await VendorService(db).dashboard(current_user.id)


@router.get("/revenue/daily", response_model=list[DailyRevenueResponse])
async def daily_revenue(
    current_user: VendorUser,
    days: int = Query(default=30, ge=1, le=365),
    db: AsyncSession = Depends(get_db),
):
    return await VendorService(db).daily_revenue(current_user.id, days=days)


@router.get("/revenue/monthly", response_model=list[MonthlyRevenueResponse])
async def monthly_revenue(
    current_user: VendorUser,
    months: int = Query(default=12, ge=1, le=60),
    db: AsyncSession = Depends(get_db),
):
    return await VendorService(db).monthly_revenue(current_user.id, months=months)


@router.get("/orders", response_model=PaginatedResponse[VendorOrderResponse])
async def vendor_orders(
    current_user: VendorUser,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    order_status: OrderStatus | None = Query(default=None, alias="status"),
    db: AsyncSession = Depends(get_db),
):
    result = await VendorService(db).orders(
        current_user.id,
        page=page,
        page_size=page_size,
        status=order_status,
    )
    return {
        **result,
        "items": [VendorOrderResponse.model_validate(item) for item in result["items"]],
    }


@router.get("/orders/summary")
async def order_summary(current_user: VendorUser, db: AsyncSession = Depends(get_db)):
    return await VendorService(db).order_summary(current_user.id)


@router.patch(
    "/orders/{order_id}/status",
    response_model=VendorOrderStatusUpdateResponse,
)
async def update_order_status(
    order_id: UUID,
    payload: OrderStatusRequest,
    current_user: VendorUser,
    db: AsyncSession = Depends(get_db),
):
    return await VendorService(db).update_order_status(
        current_user.id,
        order_id,
        payload.status,
    )


@router.get("/products", response_model=PaginatedResponse[VendorProductResponse])
async def vendor_products(
    current_user: VendorUser,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=100, ge=1, le=200),
    search: str | None = Query(default=None, max_length=200),
    db: AsyncSession = Depends(get_db),
):
    result = await VendorService(db).products(
        current_user.id,
        page=page,
        page_size=page_size,
        search=search,
    )
    return {
        **result,
        "items": [
            VendorProductResponse.model_validate(item) for item in result["items"]
        ],
    }


@router.get("/products/{product_id}", response_model=VendorProductDetailResponse)
async def get_vendor_product(
    product_id: UUID, current_user: VendorUser, db: AsyncSession = Depends(get_db)
):
    product = await ProductService(db).get_by_id(product_id, active_only=False)
    if current_user.role == UserRole.VENDOR and product.vendor_id != current_user.id:
        raise ForbiddenException("You can only access products owned by your store")
    return product


@router.get("/reports/export")
async def export_report(
    current_user: VendorUser,
    days: int = Query(default=30, ge=1, le=365),
    db: AsyncSession = Depends(get_db),
):
    rows = await VendorService(db).export_rows(current_user.id, days=days)
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "Order Number",
            "Date",
            "Status",
            "Product",
            "SKU",
            "Quantity",
            "Unit Price",
            "Total",
        ]
    )
    for row in rows:
        writer.writerow(
            [
                row["order_number"],
                row["created_at"].date().isoformat(),
                row["status"].value,
                row["product_name"],
                row["sku"],
                row["quantity"],
                f"{row['unit_price']:.2f}",
                f"{row['total_price']:.2f}",
            ]
        )
    filename = f"vendor_report_{datetime.now(UTC).strftime('%Y%m%d')}_{days}days.csv"
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
