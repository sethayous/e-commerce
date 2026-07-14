"""Variant-based inventory and stock-transaction endpoints."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.common import ensure_variant_manager, paginated_payload
from app.api.contracts import InventoryCreateRequest
from app.core.database.session import get_db
from app.core.security.dependencies import AdminUser, VendorUser
from app.schemas.common import PaginatedResponse
from app.schemas.inventory import (
    InventoryAdjustmentRequest,
    InventoryResponse,
    InventoryTransactionResponse,
    InventoryUpdateRequest,
)
from app.services.inventory_service import InventoryService
from app.services.product_variant_service import ProductVariantService

router = APIRouter(prefix="/inventory", tags=["Inventory"])


async def _managed_variant(variant_id: UUID, actor: VendorUser, db: AsyncSession):
    variant = await ProductVariantService(db).get(variant_id)
    ensure_variant_manager(actor, variant)
    return variant


@router.get("/variants/{variant_id}", response_model=InventoryResponse)
async def get_inventory(
    variant_id: UUID, current_user: VendorUser, db: AsyncSession = Depends(get_db)
):
    await _managed_variant(variant_id, current_user, db)
    return await InventoryService(db).get_by_variant(variant_id)


@router.post(
    "/variants/{variant_id}",
    response_model=InventoryResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_inventory(
    variant_id: UUID,
    payload: InventoryCreateRequest,
    current_user: VendorUser,
    db: AsyncSession = Depends(get_db),
):
    await _managed_variant(variant_id, current_user, db)
    return await InventoryService(db).create_for_variant(
        variant_id,
        performed_by=current_user.id,
        **payload.model_dump(),
    )


@router.patch("/variants/{variant_id}", response_model=InventoryResponse)
async def update_inventory(
    variant_id: UUID,
    payload: InventoryUpdateRequest,
    current_user: VendorUser,
    db: AsyncSession = Depends(get_db),
):
    await _managed_variant(variant_id, current_user, db)
    return await InventoryService(db).update_configuration(variant_id, payload)


@router.post("/variants/{variant_id}/adjustments", response_model=InventoryResponse)
async def adjust_inventory(
    variant_id: UUID,
    payload: InventoryAdjustmentRequest,
    current_user: VendorUser,
    db: AsyncSession = Depends(get_db),
):
    await _managed_variant(variant_id, current_user, db)
    return await InventoryService(db).adjust(
        variant_id,
        payload,
        performed_by=current_user.id,
    )


@router.get(
    "/variants/{variant_id}/transactions",
    response_model=PaginatedResponse[InventoryTransactionResponse],
)
async def list_transactions(
    variant_id: UUID,
    current_user: VendorUser,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    await _managed_variant(variant_id, current_user, db)
    inventory = await InventoryService(db).get_by_variant(variant_id)
    result = await InventoryService(db).list_transactions(
        inventory.id,
        page=page,
        page_size=page_size,
    )
    return paginated_payload(result, InventoryTransactionResponse)


@router.get("/low-stock", response_model=list[InventoryResponse])
async def low_stock(
    current_user: AdminUser,
    limit: int = Query(default=100, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
):
    return await InventoryService(db).list_low_stock(limit=limit)
