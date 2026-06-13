"""
Vendor Dashboard API
====================
All endpoints in this router require the user to have VENDOR, ADMIN,
or SUPER_ADMIN role (enforced by the VendorUser dependency).

A vendor can only see and modify data that belongs to their own store.
Admin users can access this router to view any vendor's data.

Endpoints:
    GET  /vendor/dashboard            - KPI summary (revenue, order counts, product stats)
    GET  /vendor/revenue/daily        - Last 30 days of daily revenue (for line chart)
    GET  /vendor/revenue/monthly      - Last 12 months of monthly revenue (for bar chart)
    GET  /vendor/orders               - Paginated list of orders containing vendor products
    GET  /vendor/orders/summary       - Order counts grouped by status
    GET  /vendor/products             - Vendor's product catalogue (active only)
    GET  /vendor/products/{id}        - Single product detail (for edit page pre-fill)
    GET  /vendor/reports/export       - Download CSV report (streaming response)
"""

from __future__ import annotations

import csv
import io
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database.session import get_db
from app.core.exceptions.http import NotFoundException
from app.core.security.dependencies import VendorUser
from app.models.catalog.product import Product
from app.models.enums.order import OrderStatus
from app.models.inventory.inventory import Inventory
from app.models.orders.order import Order
from app.models.orders.order_item import OrderItem

router = APIRouter(prefix="/vendor", tags=["Vendor"])


# ─────────────────────────────────────────────────────────────────────────────
# DASHBOARD KPIs
# Returns today's revenue, this month's revenue, and order/product counts.
# The frontend uses this to populate the four summary cards at the top.
# ─────────────────────────────────────────────────────────────────────────────
@router.get("/dashboard", summary="Vendor dashboard KPI cards")
async def vendor_dashboard(
    current_user: VendorUser,
    db: AsyncSession = Depends(get_db),
) -> dict:
    vendor_id = current_user.id
    today = datetime.now(UTC).date()
    month_start = today.replace(day=1)

    # Compute revenue for two time windows (today and current month)
    today_rev = await _vendor_revenue(
        db, vendor_id, datetime.combine(today, datetime.min.time()).replace(tzinfo=UTC)
    )
    month_rev = await _vendor_revenue(
        db,
        vendor_id,
        datetime.combine(month_start, datetime.min.time()).replace(tzinfo=UTC),
    )

    # Count orders in different states
    total_orders = await _count_vendor_orders(db, vendor_id)
    completed = await _count_vendor_orders(db, vendor_id, OrderStatus.DELIVERED)
    ongoing = await _count_vendor_orders(
        db,
        vendor_id,
        [OrderStatus.CONFIRMED, OrderStatus.PROCESSING, OrderStatus.SHIPPED],
    )
    pending = await _count_vendor_orders(db, vendor_id, OrderStatus.PENDING)

    # Product and stock stats
    product_count = (
        await db.scalar(
            select(func.count(Product.id)).where(
                Product.vendor_id == vendor_id, Product.is_active == True
            )
        )
        or 0
    )

    # Count products whose available stock is at or below the reorder threshold
    low_stock = (
        await db.scalar(
            select(func.count(Inventory.id))
            .join(Product, Product.id == Inventory.product_id)
            .where(
                Product.vendor_id == vendor_id,
                Inventory.quantity_available <= Inventory.reorder_point,
            )
        )
        or 0
    )

    return {
        "revenue": {"today": float(today_rev), "this_month": float(month_rev)},
        "orders": {
            "total": total_orders,
            "completed": completed,
            "ongoing": ongoing,
            "pending": pending,
        },
        "products": {"total": product_count, "low_stock": low_stock},
    }


# ─────────────────────────────────────────────────────────────────────────────
# REVENUE CHARTS
# ─────────────────────────────────────────────────────────────────────────────
@router.get("/revenue/daily", summary="Daily revenue for line chart (last N days)")
async def daily_revenue(
    current_user: VendorUser,
    days: int = Query(default=30, ge=7, le=90),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    """
    Returns one record per day.  Days with no sales are omitted (join gaps
    on the frontend if needed).  Revenue only counts non-cancelled orders.
    """
    vendor_id = current_user.id
    since = datetime.now(UTC) - timedelta(days=days)

    result = await db.execute(
        text("""
            SELECT
                DATE_TRUNC('day', o.created_at AT TIME ZONE 'UTC') AS day,
                COUNT(DISTINCT o.id)              AS orders,
                COALESCE(SUM(oi.total_price), 0)  AS revenue
            FROM order_items oi
            JOIN orders  o ON o.id  = oi.order_id
            JOIN products p ON p.id = oi.product_id
            WHERE p.vendor_id = :vendor_id
              AND o.status NOT IN ('CANCELLED', 'REFUNDED')
              AND o.created_at >= :since
            GROUP BY 1
            ORDER BY 1
        """),
        {"vendor_id": str(vendor_id), "since": since},
    )
    return [
        {
            "date": str(r.day.date()),
            "orders": int(r.orders),
            "revenue": float(r.revenue),
        }
        for r in result.all()
    ]


@router.get(
    "/revenue/monthly", summary="Monthly revenue for bar chart (last 12 months)"
)
async def monthly_revenue(
    current_user: VendorUser,
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    """Returns one record per calendar month, most-recent 12 months only."""
    vendor_id = current_user.id
    since = datetime.now(UTC) - timedelta(days=365)

    result = await db.execute(
        text("""
            SELECT
                DATE_TRUNC('month', o.created_at AT TIME ZONE 'UTC') AS month,
                COUNT(DISTINCT o.id)              AS orders,
                COALESCE(SUM(oi.total_price), 0)  AS revenue
            FROM order_items oi
            JOIN orders  o ON o.id  = oi.order_id
            JOIN products p ON p.id = oi.product_id
            WHERE p.vendor_id = :vendor_id
              AND o.status NOT IN ('CANCELLED', 'REFUNDED')
              AND o.created_at >= :since
            GROUP BY 1
            ORDER BY 1
        """),
        {"vendor_id": str(vendor_id), "since": since},
    )
    return [
        {
            "month": str(r.month.date())[:7],
            "orders": int(r.orders),
            "revenue": float(r.revenue),
        }
        for r in result.all()
    ]


# ─────────────────────────────────────────────────────────────────────────────
# ORDERS
# ─────────────────────────────────────────────────────────────────────────────
@router.get("/orders", summary="Orders containing this vendor's products")
async def vendor_orders(
    current_user: VendorUser,
    status: Optional[str] = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """
    An order is "this vendor's" if at least one OrderItem in it refers to
    a product that belongs to this vendor.  We find those orders with a
    subquery rather than joining all items (avoids duplicates).
    """
    vendor_id = current_user.id

    # Subquery: find order IDs that contain at least one vendor product
    subq = (
        select(OrderItem.order_id)
        .join(Product, Product.id == OrderItem.product_id)
        .where(Product.vendor_id == vendor_id)
        .distinct()
        .subquery()
    )

    base_filter = [Order.id.in_(select(subq.c.order_id))]
    if status:
        base_filter.append(Order.status == status)

    # Total count for pagination metadata
    count = await db.scalar(select(func.count(Order.id)).where(*base_filter)) or 0

    result = await db.execute(
        select(Order)
        .where(*base_filter)
        .order_by(Order.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    orders = result.scalars().all()

    return {
        "items": [
            {
                "id": str(o.id),
                "order_number": o.order_number,
                "status": o.status,
                "total_amount": float(o.total_amount),
                "created_at": o.created_at.isoformat(),
                "shipping_address": o.shipping_address,
            }
            for o in orders
        ],
        "total": count,
        "page": page,
        "page_size": page_size,
    }


@router.get(
    "/orders/summary", summary="Order status counts for the status breakdown pills"
)
async def orders_summary(
    current_user: VendorUser,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Returns a dict like {pending: 3, confirmed: 5, ...} for the status pills."""
    v = current_user.id
    return {
        "pending": await _count_vendor_orders(db, v, OrderStatus.PENDING),
        "confirmed": await _count_vendor_orders(db, v, OrderStatus.CONFIRMED),
        "processing": await _count_vendor_orders(db, v, OrderStatus.PROCESSING),
        "shipped": await _count_vendor_orders(db, v, OrderStatus.SHIPPED),
        "delivered": await _count_vendor_orders(db, v, OrderStatus.DELIVERED),
        "cancelled": await _count_vendor_orders(db, v, OrderStatus.CANCELLED),
    }


# ─────────────────────────────────────────────────────────────────────────────
# PRODUCTS
# ─────────────────────────────────────────────────────────────────────────────
@router.get("/products", summary="Vendor's active product list with stock")
async def vendor_products(
    current_user: VendorUser,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=100, ge=1, le=200),
    search: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """
    Returns only active products (is_active=True).
    Inactive products were soft-deleted and should not appear in the UI.
    Includes current stock level from the Inventory table.
    """
    vendor_id = current_user.id

    # Build the base query — outer-join Inventory so products without
    # an inventory row still appear (stock defaults to 0)
    stmt = (
        select(Product, Inventory)
        .outerjoin(Inventory, Inventory.product_id == Product.id)
        .where(Product.vendor_id == vendor_id, Product.is_active == True)
    )
    if search:
        stmt = stmt.where(
            Product.name.ilike(f"%{search}%") | Product.sku.ilike(f"%{search}%")
        )

    count = (
        await db.scalar(
            select(func.count(Product.id)).where(
                Product.vendor_id == vendor_id,
                Product.is_active == True,
                *([Product.name.ilike(f"%{search}%")] if search else []),
            )
        )
        or 0
    )

    result = await db.execute(
        stmt.order_by(Product.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )

    items = []
    for product, inv in result.all():
        items.append(
            {
                "id": str(product.id),
                "name": product.name,
                "slug": product.slug,
                "sku": product.sku,
                "base_price": float(product.base_price),
                "sale_price": float(product.sale_price) if product.sale_price else None,
                "is_active": product.is_active,
                "is_featured": product.is_featured,
                "stock": inv.quantity_available if inv else 0,
                "average_rating": float(product.average_rating),
                "review_count": product.review_count,
                "view_count": product.view_count,
            }
        )

    return {"items": items, "total": count, "page": page, "page_size": page_size}


@router.get(
    "/products/{product_id}",
    summary="Get a single vendor product by UUID (used by edit page)",
)
async def get_vendor_product(
    product_id: UUID,
    current_user: VendorUser,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """
    Used by the edit page to pre-fill the form with current values.

    Security: vendors can only fetch their own products.
    Admins can fetch any product via this endpoint.

    Returns the full product record including current stock level.
    Raises 404 if the product doesn't exist or doesn't belong to this vendor.
    """
    # Build the filter — admins bypass the vendor ownership check
    from app.models import UserRole

    filters = [Product.id == product_id]
    if current_user.role == UserRole.VENDOR:
        # Only add vendor filter for non-admin users
        filters.append(Product.vendor_id == current_user.id)

    result = await db.execute(
        select(Product, Inventory)
        .outerjoin(Inventory, Inventory.product_id == Product.id)
        .where(*filters)
    )
    row = result.one_or_none()
    if not row:
        raise NotFoundException("Product", product_id)

    product, inv = row
    return {
        "id": str(product.id),
        "name": product.name,
        "slug": product.slug,
        "sku": product.sku,
        "description": product.description,
        "short_description": product.short_description,
        "base_price": float(product.base_price),
        "sale_price": float(product.sale_price) if product.sale_price else None,
        "is_active": product.is_active,
        "is_featured": product.is_featured,
        "stock": inv.quantity_available if inv else 0,
        "category_id": str(product.category_id),
        "average_rating": float(product.average_rating),
        "review_count": product.review_count,
    }


# ─────────────────────────────────────────────────────────────────────────────
# REPORTS
# ─────────────────────────────────────────────────────────────────────────────
@router.get("/reports/export", summary="Download vendor CSV report (streaming)")
async def export_report(
    current_user: VendorUser,
    days: int = Query(default=30, ge=1, le=365),
    db: AsyncSession = Depends(get_db),
) -> StreamingResponse:
    """
    Generates a CSV file with one row per order item and streams it to the
    browser as a download.  Uses StreamingResponse so large exports don't
    block the server.
    """
    vendor_id = current_user.id
    since = datetime.now(UTC) - timedelta(days=days)

    result = await db.execute(
        text("""
            SELECT o.order_number, o.created_at::date AS order_date, o.status,
                   oi.product_name, oi.sku, oi.quantity, oi.unit_price, oi.total_price
            FROM order_items oi
            JOIN orders o ON o.id = oi.order_id
            JOIN products p ON p.id = oi.product_id
            WHERE p.vendor_id = :vendor_id AND o.created_at >= :since
            ORDER BY o.created_at DESC
        """),
        {"vendor_id": str(vendor_id), "since": since},
    )
    rows = result.all()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "Order Number",
            "Date",
            "Status",
            "Product",
            "SKU",
            "Qty",
            "Unit Price",
            "Total",
        ]
    )
    for r in rows:
        writer.writerow(
            [
                r.order_number,
                r.order_date,
                r.status,
                r.product_name,
                r.sku,
                r.quantity,
                f"{r.unit_price:.2f}",
                f"{r.total_price:.2f}",
            ]
        )

    filename = f"vendor_report_{datetime.now(UTC).strftime('%Y%m%d')}_{days}days.csv"
    return StreamingResponse(
        io.BytesIO(output.getvalue().encode()),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


# ─────────────────────────────────────────────────────────────────────────────
# PRIVATE HELPER FUNCTIONS
# ─────────────────────────────────────────────────────────────────────────────


async def _vendor_revenue(
    db: AsyncSession, vendor_id: UUID, since: datetime
) -> Decimal:
    """
    Sum of order_items.total_price for all non-cancelled orders placed after
    `since` that contain at least one product belonging to this vendor.
    """
    result = await db.scalar(
        select(func.coalesce(func.sum(OrderItem.total_price), 0))
        .join(Product, Product.id == OrderItem.product_id)
        .join(Order, Order.id == OrderItem.order_id)
        .where(
            Product.vendor_id == vendor_id,
            Order.status.notin_([OrderStatus.CANCELLED, OrderStatus.REFUNDED]),
            Order.created_at >= since,
        )
    )
    return result or Decimal("0.00")


async def _count_vendor_orders(
    db: AsyncSession,
    vendor_id: UUID,
    status=None,  # None = all statuses, OrderStatus value = filter, list = IN filter
) -> int:
    """
    Count orders that contain at least one product from this vendor.
    Optionally filter by one or more order statuses.
    """
    # Step 1: find order IDs that have a vendor product
    subq = (
        select(OrderItem.order_id)
        .join(Product, Product.id == OrderItem.product_id)
        .where(Product.vendor_id == vendor_id)
        .distinct()
        .subquery()
    )

    # Step 2: count matching orders
    base = select(func.count(Order.id)).where(Order.id.in_(select(subq.c.order_id)))
    if isinstance(status, list):
        base = base.where(Order.status.in_(status))
    elif status is not None:
        base = base.where(Order.status == status)

    return await db.scalar(base) or 0
