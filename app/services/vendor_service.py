"""Vendor dashboard, fulfillment, and store-profile service."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums.order import OrderStatus
from app.repositories.reporting_repository import ReportingRepository
from app.repositories.user_repository import UserRepository
from app.services.order_service import OrderService


class VendorService:
    def __init__(self, db: AsyncSession) -> None:
        self._db = db
        self._reports = ReportingRepository(db)
        self._users = UserRepository(db)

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
            vendor_id, page=page, page_size=page_size, status=status
        )

    async def order_summary(self, vendor_id: UUID) -> dict[str, int]:
        return await self._reports.vendor_order_status_counts(vendor_id)

    async def update_order_status(
        self, vendor_id: UUID, order_id: UUID, status: OrderStatus
    ) -> dict:
        fulfillment = await OrderService(self._db).update_vendor_fulfillment_status(
            vendor_id, order_id, status
        )
        return {
            "id": order_id,
            "fulfillment_id": fulfillment.id,
            "status": fulfillment.status,
            "payment_status": fulfillment.payment_status,
        }

    async def confirm_aba_payment(self, vendor_id: UUID, order_id: UUID) -> dict:
        fulfillment = await OrderService(self._db).confirm_vendor_aba_payment(
            vendor_id, order_id
        )
        return {
            "order_id": order_id,
            "fulfillment_id": fulfillment.id,
            "status": fulfillment.status,
            "payment_status": fulfillment.payment_status,
        }

    async def profile(self, vendor_id: UUID):
        return await self._users.get_or_raise(vendor_id)

    async def update_profile_asset(
        self, vendor_id: UUID, *, avatar_url: str | None = None, aba_qr_url: str | None = None
    ):
        vendor = await self._users.get_or_raise(vendor_id)
        changes: dict[str, str | None] = {}
        if avatar_url is not None:
            changes["avatar_url"] = avatar_url
        if aba_qr_url is not None:
            changes["aba_qr_url"] = aba_qr_url
        return await self._users.update(vendor, changes)

    async def products(
        self,
        vendor_id: UUID,
        *,
        page: int = 1,
        page_size: int = 100,
        search: str | None = None,
    ) -> dict:
        return await self._reports.vendor_products(
            vendor_id, page=page, page_size=page_size, search=search
        )

    async def export_rows(self, vendor_id: UUID, *, days: int = 30) -> list[dict]:
        return await self._reports.vendor_export_rows(vendor_id, days=days)
