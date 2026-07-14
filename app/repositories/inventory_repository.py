"""Inventory aggregate and transaction persistence queries."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.inventory.inventory import Inventory
from app.models.inventory.inventory_transaction import InventoryTransaction
from app.repositories.base import BaseRepository, PageResult


class InventoryRepository(BaseRepository[Inventory]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(Inventory, db)

    async def get_by_variant_id(
        self,
        variant_id: UUID,
        *,
        include_transactions: bool = False,
        for_update: bool = False,
    ) -> Inventory | None:
        stmt = (
            select(Inventory)
            .where(Inventory.variant_id == variant_id)
            .options(selectinload(Inventory.variant))
        )
        if include_transactions:
            stmt = stmt.options(selectinload(Inventory.transactions))
        if for_update:
            stmt = stmt.with_for_update()

        result = await self._db.execute(stmt)
        return result.unique().scalar_one_or_none()

    async def get_for_update(self, inventory_id: UUID) -> Inventory | None:
        return await self.get_by_id(inventory_id, for_update=True)

    async def list_by_variant_ids(
        self,
        variant_ids: list[UUID],
    ) -> list[Inventory]:
        if not variant_ids:
            return []

        result = await self._db.execute(
            select(Inventory)
            .where(Inventory.variant_id.in_(variant_ids))
            .options(selectinload(Inventory.variant))
        )
        inventories = list(result.scalars().all())
        by_variant = {inventory.variant_id: inventory for inventory in inventories}
        return [
            by_variant[variant_id]
            for variant_id in variant_ids
            if variant_id in by_variant
        ]

    async def list_low_stock(self, *, limit: int = 100) -> list[Inventory]:
        return await self.get_all(
            filters=[
                (Inventory.quantity_on_hand - Inventory.quantity_reserved)
                <= Inventory.reorder_point
            ],
            order_by=(
                (Inventory.quantity_on_hand - Inventory.quantity_reserved).asc(),
                Inventory.updated_at.asc(),
            ),
            options=[selectinload(Inventory.variant)],
            limit=limit,
        )


class InventoryTransactionRepository(BaseRepository[InventoryTransaction]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(InventoryTransaction, db)

    async def list_for_inventory(
        self,
        inventory_id: UUID,
        *,
        page: int = 1,
        page_size: int = 50,
    ) -> PageResult[InventoryTransaction]:
        return await self.paginate(
            page=page,
            page_size=page_size,
            filters=[InventoryTransaction.inventory_id == inventory_id],
            order_by=InventoryTransaction.created_at.desc(),
            options=[selectinload(InventoryTransaction.user)],
        )

    async def get_by_reference(
        self,
        inventory_id: UUID,
        reference: str,
    ) -> InventoryTransaction | None:
        result = await self._db.execute(
            select(InventoryTransaction).where(
                InventoryTransaction.inventory_id == inventory_id,
                InventoryTransaction.reference == reference.strip(),
            )
        )
        return result.scalar_one_or_none()
