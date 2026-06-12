"""
Inventory Management API.

GET  /api/v1/inventory/{product_id}         – get stock levels (vendor/admin)
PUT  /api/v1/inventory/{product_id}/stock   – set absolute stock quantity (admin)
POST /api/v1/inventory/{product_id}/adjust  – relative stock adjustment (admin)
GET  /api/v1/inventory/alerts               – low-stock alerts (admin)
GET  /api/v1/inventory/                     – paginated inventory list (admin)
"""

from decimal import Decimal
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.database.session import get_db
from app.core.exceptions.http import NotFoundException, ValidationException
from app.core.security.dependencies import AdminUser, VendorUser
from app.models import Inventory, Product
from app.services.product_service import ProductService

router = APIRouter(prefix="/inventory", tags=["Inventory"])


@router.get(
    "/{product_id}",
    summary="Get stock levels for a product",
)
async def get_inventory(
    product_id: UUID,
    current_user: VendorUser,
    db: AsyncSession = Depends(get_db),
) -> dict:
    result = await db.execute(
        select(Inventory, Product)
        .join(Product, Product.id == Inventory.product_id)
        .where(Inventory.product_id == product_id)
    )
    row = result.one_or_none()
    if not row:
        raise NotFoundException("Inventory record for product", product_id)

    inv, product = row
    return {
        "product_id": str(product_id),
        "product_name": product.name,
        "sku": product.sku,
        "quantity_available": inv.quantity_available,
        "quantity_reserved": inv.quantity_reserved,
        "quantity_on_hand": inv.quantity_available - inv.quantity_reserved,
        "reorder_point": inv.reorder_point,
        "reorder_quantity": inv.reorder_quantity,
        "warehouse_location": inv.warehouse_location,
        "is_low_stock": inv.quantity_available <= inv.reorder_point,
    }


@router.put(
    "/{product_id}/stock",
    summary="Set absolute stock quantity (Admin only)",
)
async def set_stock(
    product_id: UUID,
    quantity: int = Query(ge=0, description="New absolute stock quantity"),
    warehouse_location: Optional[str] = None,
    current_user: AdminUser = None,
    db: AsyncSession = Depends(get_db),
) -> dict:
    result = await db.execute(
        select(Inventory).where(Inventory.product_id == product_id)
    )
    inv = result.scalar_one_or_none()
    if not inv:
        raise NotFoundException("Inventory record for product", product_id)

    inv.quantity_available = quantity
    if warehouse_location is not None:
        inv.warehouse_location = warehouse_location
    db.add(inv)
    await db.flush()

    return {
        "product_id": str(product_id),
        "quantity_available": inv.quantity_available,
        "message": f"Stock updated to {quantity} units",
    }


@router.post(
    "/{product_id}/adjust",
    summary="Relative stock adjustment — positive = restock, negative = write-off (Admin only)",
)
async def adjust_stock(
    product_id: UUID,
    delta: int = Query(description="Stock change (+ or -)"),
    reason: str = Query(default="manual_adjustment", max_length=200),
    current_user: AdminUser = None,
    db: AsyncSession = Depends(get_db),
) -> dict:
    if delta == 0:
        raise ValidationException("Delta cannot be zero")

    service = ProductService(db)
    inventory = await service.update_stock(product_id, delta)

    return {
        "product_id": str(product_id),
        "delta": delta,
        "new_quantity": inventory.quantity_available,
        "reason": reason,
        "message": f"Stock {'increased' if delta > 0 else 'decreased'} by {abs(delta)} units",
    }


@router.put(
    "/{product_id}/reorder-settings",
    summary="Update reorder point and quantity (Admin only)",
)
async def update_reorder_settings(
    product_id: UUID,
    reorder_point: int = Query(ge=0),
    reorder_quantity: int = Query(ge=1),
    current_user: AdminUser = None,
    db: AsyncSession = Depends(get_db),
) -> dict:
    result = await db.execute(
        select(Inventory).where(Inventory.product_id == product_id)
    )
    inv = result.scalar_one_or_none()
    if not inv:
        raise NotFoundException("Inventory record for product", product_id)

    inv.reorder_point = reorder_point
    inv.reorder_quantity = reorder_quantity
    db.add(inv)
    await db.flush()

    return {
        "product_id": str(product_id),
        "reorder_point": reorder_point,
        "reorder_quantity": reorder_quantity,
    }


@router.get(
    "/",
    summary="Paginated inventory overview (Admin only)",
)
async def list_inventory(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    low_stock_only: bool = False,
    current_user: AdminUser = None,
    db: AsyncSession = Depends(get_db),
) -> dict:
    stmt = (
        select(Inventory, Product)
        .join(Product, Product.id == Inventory.product_id)
        .where(Product.is_active == True)
    )
    if low_stock_only:
        stmt = stmt.where(Inventory.quantity_available <= Inventory.reorder_point)

    stmt = stmt.order_by(Inventory.quantity_available.asc())
    result = await db.execute(
        stmt.offset((page - 1) * page_size).limit(page_size)
    )
    rows = result.all()

    items = [
        {
            "product_id": str(inv.product_id),
            "product_name": product.name,
            "sku": product.sku,
            "quantity_available": inv.quantity_available,
            "quantity_reserved": inv.quantity_reserved,
            "reorder_point": inv.reorder_point,
            "is_low_stock": inv.quantity_available <= inv.reorder_point,
            "warehouse_location": inv.warehouse_location,
        }
        for inv, product in rows
    ]

    return {
        "items": items,
        "page": page,
        "page_size": page_size,
        "count": len(items),
    }
