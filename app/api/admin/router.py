"""
Admin API — Create/manage vendor accounts + view all store reports.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database.session import get_db
from app.core.exceptions.http import ConflictException, NotFoundException
from app.core.security.dependencies import AdminUser
from app.core.security.tokens import hash_password
from app.models.auth.user import User
from app.models.catalog.product import Product
from app.models.enums.order import OrderStatus
from app.models.enums.user import UserRole
from app.models.orders.order import Order
from app.schemas.user import UserResponse

router = APIRouter(prefix="/admin", tags=["Admin"])


class CreateVendorRequest(BaseModel):
    email: EmailStr
    username: str = Field(min_length=3, max_length=30)
    password: str = Field(min_length=8)
    full_name: str = Field(min_length=2)
    phone: Optional[str] = None


# ── Vendor management ──────────────────────────────────────────────────────────


@router.post(
    "/vendors",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new vendor account",
)
async def create_vendor(
    payload: CreateVendorRequest,
    current_user: AdminUser,
    db: AsyncSession = Depends(get_db),
) -> UserResponse:
    # Check uniqueness
    existing_email = await db.scalar(
        select(User).where(User.email == payload.email.lower())
    )
    if existing_email:
        raise ConflictException(f"Email '{payload.email}' is already registered")
    existing_username = await db.scalar(
        select(User).where(User.username == payload.username)
    )
    if existing_username:
        raise ConflictException(f"Username '{payload.username}' is already taken")

    vendor = User(
        email=payload.email.lower(),
        username=payload.username,
        hashed_password=hash_password(payload.password),
        full_name=payload.full_name,
        phone=payload.phone,
        role=UserRole.VENDOR,
        is_active=True,
        is_email_verified=True,
    )
    db.add(vendor)
    await db.flush()
    return UserResponse.model_validate(vendor)


@router.get("/vendors", summary="List all vendor accounts")
async def list_vendors(
    current_user: AdminUser,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    search: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
) -> dict:
    stmt = select(User).where(User.role == UserRole.VENDOR)
    if search:
        stmt = stmt.where(
            User.full_name.ilike(f"%{search}%") | User.email.ilike(f"%{search}%")
        )
    total = await db.scalar(
        select(func.count(User.id)).where(
            User.role == UserRole.VENDOR,
            *([User.full_name.ilike(f"%{search}%")] if search else []),
        )
    )
    result = await db.execute(
        stmt.order_by(User.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    vendors = result.scalars().all()
    print("TOTAL VENDORS:", total)
    print("VENDORS FOUND:", len(vendors))
    return {
        "items": [UserResponse.model_validate(v) for v in vendors],
        "total": total or 0,
        "page": page,
        "page_size": page_size,
    }


@router.patch("/vendors/{vendor_id}/status", summary="Activate or deactivate a vendor")
async def toggle_vendor_status(
    vendor_id: UUID,
    is_active: bool,
    current_user: AdminUser,
    db: AsyncSession = Depends(get_db),
) -> UserResponse:
    vendor = await db.scalar(
        select(User).where(User.id == vendor_id, User.role == UserRole.VENDOR)
    )
    if not vendor:
        raise NotFoundException("Vendor", vendor_id)
    vendor.is_active = is_active
    db.add(vendor)
    await db.flush()
    return UserResponse.model_validate(vendor)


# ── Store reports ──────────────────────────────────────────────────────────────


@router.get(
    "/reports/stores", summary="Revenue and order summary for all vendor stores"
)
async def all_stores_report(
    current_user: AdminUser,
    days: int = Query(default=30, ge=1, le=365),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    since = datetime.now(UTC) - timedelta(days=days)
    result = await db.execute(
        text("""
            SELECT
                u.id                              AS vendor_id,
                u.full_name                       AS vendor_name,
                u.email                           AS vendor_email,
                COUNT(DISTINCT p.id)              AS product_count,
                COUNT(DISTINCT oi.order_id)       AS order_count,
                COALESCE(SUM(oi.total_price), 0)  AS revenue
            FROM users u
            LEFT JOIN products p  ON p.vendor_id = u.id AND p.is_active = true
            LEFT JOIN order_items oi ON oi.product_id = p.id
            LEFT JOIN orders o  ON o.id = oi.order_id
                                AND o.status NOT IN ('CANCELLED','REFUNDED')
                                AND o.created_at >= :since
            WHERE u.role = 'VENDOR'
            GROUP BY u.id, u.full_name, u.email
            ORDER BY revenue DESC
        """),
        {"since": since},
    )
    return [
        {
            "vendor_id": str(row.vendor_id),
            "vendor_name": row.vendor_name,
            "vendor_email": row.vendor_email,
            "product_count": int(row.product_count),
            "order_count": int(row.order_count),
            "revenue": float(row.revenue),
        }
        for row in result.all()
    ]


@router.get(
    "/reports/stores/{vendor_id}", summary="Detailed report for a specific vendor store"
)
async def store_detail_report(
    vendor_id: UUID,
    current_user: AdminUser,
    days: int = Query(default=30, ge=1, le=365),
    db: AsyncSession = Depends(get_db),
) -> dict:
    vendor = await db.scalar(
        select(User).where(User.id == vendor_id, User.role == UserRole.VENDOR)
    )
    if not vendor:
        raise NotFoundException("Vendor", vendor_id)

    since = datetime.now(UTC) - timedelta(days=days)

    # Daily revenue
    daily = await db.execute(
        text("""
            SELECT
                DATE_TRUNC('day', o.created_at AT TIME ZONE 'UTC') AS day,
                COUNT(DISTINCT o.id)              AS orders,
                COALESCE(SUM(oi.total_price), 0)  AS revenue
            FROM order_items oi
            JOIN orders o ON o.id = oi.order_id
            JOIN products p ON p.id = oi.product_id
            WHERE p.vendor_id = :vendor_id
              AND o.status NOT IN ('CANCELLED', 'REFUNDED')
              AND o.created_at >= :since
            GROUP BY 1 ORDER BY 1
        """),
        {"vendor_id": str(vendor_id), "since": since},
    )

    # Top products
    top = await db.execute(
        text("""
            SELECT oi.product_name, SUM(oi.quantity) AS units, SUM(oi.total_price) AS revenue
            FROM order_items oi
            JOIN orders o ON o.id = oi.order_id
            JOIN products p ON p.id = oi.product_id
            WHERE p.vendor_id = :vendor_id
              AND o.status NOT IN ('CANCELLED', 'REFUNDED')
              AND o.created_at >= :since
            GROUP BY oi.product_name ORDER BY revenue DESC LIMIT 10
        """),
        {"vendor_id": str(vendor_id), "since": since},
    )

    return {
        "vendor": {
            "id": str(vendor.id),
            "name": vendor.full_name,
            "email": vendor.email,
            "is_active": vendor.is_active,
        },
        "period_days": days,
        "daily_revenue": [
            {
                "date": str(r.day.date()),
                "orders": int(r.orders),
                "revenue": float(r.revenue),
            }
            for r in daily.all()
        ],
        "top_products": [
            {
                "name": r.product_name,
                "units_sold": int(r.units),
                "revenue": float(r.revenue),
            }
            for r in top.all()
        ],
    }


# ── Platform overview (admin dashboard) ───────────────────────────────────────
@router.get("/dashboard", summary="Platform-wide dashboard metrics")
async def platform_dashboard(
    current_user: AdminUser,
    db: AsyncSession = Depends(get_db),
) -> dict:
    total_vendors = await db.scalar(
        select(func.count(User.id)).where(User.role == UserRole.VENDOR, User.is_active)
    )
    total_customers = await db.scalar(
        select(func.count(User.id)).where(
            User.role == UserRole.CUSTOMER, User.is_active
        )
    )
    total_products = await db.scalar(
        select(func.count(Product.id)).where(Product.is_active)
    )
    since_30d = datetime.now(UTC) - timedelta(days=30)
    revenue_30d = await db.scalar(
        select(func.coalesce(func.sum(Order.total_amount), 0)).where(
            Order.status.in_(
                [OrderStatus.CONFIRMED, OrderStatus.SHIPPED, OrderStatus.DELIVERED]
            ),
            Order.created_at >= since_30d,
        )
    )
    orders_30d = await db.scalar(
        select(func.count(Order.id)).where(Order.created_at >= since_30d)
    )
    return {
        "vendors": total_vendors or 0,
        "customers": total_customers or 0,
        "products": total_products or 0,
        "revenue_30d": float(revenue_30d or 0),
        "orders_30d": orders_30d or 0,
    }
