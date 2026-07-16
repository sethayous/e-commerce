"""Vendor dashboard and read-model service."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions.http import ForbiddenException
from app.models.enums.order import OrderStatus
from app.repositories.reporting_repository import ReportingRepository
from app.services.order_service import OrderService


class VendorService:
    def __init__(self, db: AsyncSession) -> None:
        self._db = db
        self._reports = ReportingRepository(db)

    async def dashboard(self, vendor_id: UUID) -> dict:
        data = await self._reports.vendor_dashboard(vendor_id)
        return {
            "revenue": {
                "today": data["revenue_today"],
                "this_month": data["revenue_month"],
            },
            "orders": {
                "total": data["total_orders"],
                "completed": data["completed_orders"],
                "ongoing": data["ongoing_orders"],
                "pending": data["pending_orders"],
            },
            "products": {
                "total": data["product_count"],
                "low_stock": data["low_stock_variants"],
            },
        }

    async def daily_revenue(self, vendor_id: UUID, *, days: int = 30) -> list[dict]:
        rows = await self._reports.vendor_revenue_series(vendor_id, days=days)
        return [
            {"date": row["period"], "orders": row["orders"], "revenue": row["revenue"]}
            for row in rows
        ]

    async def monthly_revenue(self, vendor_id: UUID, *, months: int = 12) -> list[dict]:
        rows = await self._reports.vendor_revenue_series(vendor_id, months=months)
        return [
            {
                "month": row["period"].strftime("%Y-%m"),
                "orders": row["orders"],
                "revenue": row["revenue"],
            }
            for row in rows
        ]

    async def orders(
        self,
        vendor_id: UUID,
        *,
        page: int = 1,
        page_size: int = 20,
        status: OrderStatus | None = None,
    ) -> dict:
        return await self._reports.vendor_orders(
            vendor_id,
            page=page,
            page_size=page_size,
            status=status,
        )

    async def order_summary(self, vendor_id: UUID) -> dict[str, int]:
        return await self._reports.vendor_order_status_counts(vendor_id)

    async def update_order_status(
        self,
        vendor_id: UUID,
        order_id: UUID,
        status: OrderStatus,
    ) -> dict:
        if not await self._reports.vendor_has_order(vendor_id, order_id):
            raise ForbiddenException(
                "You can only update orders containing products owned by your store"
            )

        order = await OrderService(self._db).set_status(order_id, status)
        return {"id": order.id, "status": order.status}

    async def products(
        self,
        vendor_id: UUID,
        *,
        page: int = 1,
        page_size: int = 100,
        search: str | None = None,
    ) -> dict:
        return await self._reports.vendor_products(
            vendor_id,
            page=page,
            page_size=page_size,
            search=search,
        )

    async def export_rows(self, vendor_id: UUID, *, days: int = 30) -> list[dict]:
        return await self._reports.vendor_export_rows(vendor_id, days=days)
