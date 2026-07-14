"""Variant-level inventory and immutable stock-transaction service."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions.http import InsufficientStockException, NotFoundException, ValidationException
from app.models.enums.inventory import InventoryTransactionType
from app.models.inventory.inventory import Inventory
from app.models.inventory.inventory_transaction import InventoryTransaction
from app.repositories.base import PageResult
from app.repositories.inventory_repository import (
    InventoryRepository,
    InventoryTransactionRepository,
)
from app.repositories.product_variant_repository import ProductVariantRepository
from app.schemas.inventory import InventoryAdjustmentRequest, InventoryUpdateRequest

_POSITIVE_TYPES = {
    InventoryTransactionType.INITIAL_STOCK,
    InventoryTransactionType.RESTOCK,
    InventoryTransactionType.RETURN,
    InventoryTransactionType.CANCELLED_ORDER,
}
_NEGATIVE_TYPES = {
    InventoryTransactionType.PURCHASE,
    InventoryTransactionType.DAMAGED,
    InventoryTransactionType.LOST,
}


class InventoryService:
    """Apply stock changes under row locks and create matching audit records."""

    def __init__(self, db: AsyncSession) -> None:
        self._inventory = InventoryRepository(db)
        self._transactions = InventoryTransactionRepository(db)
        self._variants = ProductVariantRepository(db)

    async def get_by_variant(
        self,
        variant_id: UUID,
        *,
        include_transactions: bool = False,
    ) -> Inventory:
        inventory = await self._inventory.get_by_variant_id(
            variant_id,
            include_transactions=include_transactions,
        )
        if inventory is None:
            raise NotFoundException("Inventory", variant_id)
        return inventory

    async def create_for_variant(
        self,
        variant_id: UUID,
        *,
        initial_quantity: int = 0,
        reorder_point: int = 10,
        reorder_quantity: int = 50,
        warehouse_location: str | None = None,
        performed_by: UUID | None = None,
        reference: str | None = None,
    ) -> Inventory:
        if initial_quantity < 0:
            raise ValidationException("initial_quantity cannot be negative")
        if reorder_point < 0 or reorder_quantity < 0:
            raise ValidationException(
                "reorder_point and reorder_quantity cannot be negative"
            )
        if warehouse_location is not None and len(warehouse_location.strip()) > 100:
            raise ValidationException(
                "warehouse_location cannot exceed 100 characters"
            )
        if await self._variants.get_by_id(variant_id) is None:
            raise NotFoundException("ProductVariant", variant_id)
        if await self._inventory.get_by_variant_id(variant_id) is not None:
            raise ValidationException("Inventory already exists for this variant")

        inventory = await self._inventory.create(
            variant_id=variant_id,
            quantity_on_hand=initial_quantity,
            quantity_reserved=0,
            reorder_point=reorder_point,
            reorder_quantity=reorder_quantity,
            warehouse_location=(
                warehouse_location.strip() if warehouse_location else None
            ),
        )
        if initial_quantity:
            await self._transactions.create(
                inventory_id=inventory.id,
                quantity=initial_quantity,
                transaction_type=InventoryTransactionType.INITIAL_STOCK,
                reference=reference,
                notes="Initial inventory balance",
                performed_by=performed_by,
            )
        return inventory

    async def update_configuration(
        self,
        variant_id: UUID,
        payload: InventoryUpdateRequest,
    ) -> Inventory:
        inventory = await self.get_by_variant(variant_id)
        values = payload.model_dump(exclude_unset=True)
        if not values:
            raise ValidationException("At least one inventory field must be provided")
        return await self._inventory.update(inventory, values)

    async def adjust(
        self,
        variant_id: UUID,
        payload: InventoryAdjustmentRequest,
        *,
        performed_by: UUID | None = None,
    ) -> Inventory:
        inventory = await self._inventory.get_by_variant_id(
            variant_id,
            for_update=True,
        )
        if inventory is None:
            raise NotFoundException("Inventory", variant_id)

        self._validate_direction(payload.transaction_type, payload.quantity)
        new_on_hand = inventory.quantity_on_hand + payload.quantity
        if new_on_hand < 0:
            raise InsufficientStockException(
                getattr(inventory.variant, "name", "Variant"),
                max(inventory.quantity_on_hand - inventory.quantity_reserved, 0),
            )
        if new_on_hand < inventory.quantity_reserved:
            raise ValidationException(
                "Stock cannot be reduced below the quantity currently reserved"
            )

        inventory.quantity_on_hand = new_on_hand
        await self._inventory.update(inventory, refresh=False)
        await self._transactions.create(
            inventory_id=inventory.id,
            quantity=payload.quantity,
            transaction_type=payload.transaction_type,
            reference=payload.reference,
            notes=payload.notes,
            performed_by=performed_by,
        )
        return inventory

    async def reserve(self, variant_id: UUID, quantity: int) -> Inventory:
        if quantity <= 0:
            raise ValidationException("Reservation quantity must be greater than zero")

        inventory = await self._inventory.get_by_variant_id(
            variant_id,
            for_update=True,
        )
        if inventory is None:
            raise NotFoundException("Inventory", variant_id)

        available = inventory.quantity_on_hand - inventory.quantity_reserved
        if available < quantity:
            variant_name = getattr(inventory.variant, "name", "Variant")
            raise InsufficientStockException(variant_name, max(available, 0))

        inventory.quantity_reserved += quantity
        return await self._inventory.update(inventory, refresh=False)

    async def release_reservation(
        self,
        variant_id: UUID,
        quantity: int,
    ) -> Inventory:
        if quantity <= 0:
            raise ValidationException("Release quantity must be greater than zero")

        inventory = await self._inventory.get_by_variant_id(
            variant_id,
            for_update=True,
        )
        if inventory is None:
            raise NotFoundException("Inventory", variant_id)
        if inventory.quantity_reserved < quantity:
            raise ValidationException(
                "Cannot release more inventory than is currently reserved"
            )

        inventory.quantity_reserved -= quantity
        return await self._inventory.update(inventory, refresh=False)

    async def consume_reservation(
        self,
        variant_id: UUID,
        quantity: int,
        *,
        reference: str | None = None,
        performed_by: UUID | None = None,
    ) -> Inventory:
        if quantity <= 0:
            raise ValidationException("Consumed quantity must be greater than zero")

        inventory = await self._inventory.get_by_variant_id(
            variant_id,
            for_update=True,
        )
        if inventory is None:
            raise NotFoundException("Inventory", variant_id)
        if inventory.quantity_reserved < quantity:
            raise ValidationException(
                "Reserved inventory is lower than the quantity being consumed"
            )
        if inventory.quantity_on_hand < quantity:
            raise InsufficientStockException(
                getattr(inventory.variant, "name", "Variant"),
                inventory.quantity_on_hand,
            )

        inventory.quantity_on_hand -= quantity
        inventory.quantity_reserved -= quantity
        await self._inventory.update(inventory, refresh=False)
        await self._transactions.create(
            inventory_id=inventory.id,
            quantity=-quantity,
            transaction_type=InventoryTransactionType.PURCHASE,
            reference=reference,
            notes="Reserved stock consumed by order confirmation",
            performed_by=performed_by,
        )
        return inventory

    async def restore_cancelled_order(
        self,
        variant_id: UUID,
        quantity: int,
        *,
        reference: str | None = None,
        performed_by: UUID | None = None,
    ) -> Inventory:
        payload = InventoryAdjustmentRequest(
            quantity=quantity,
            transaction_type=InventoryTransactionType.CANCELLED_ORDER,
            reference=reference,
            notes="Stock restored after order cancellation",
        )
        return await self.adjust(
            variant_id,
            payload,
            performed_by=performed_by,
        )

    async def list_transactions(
        self,
        inventory_id: UUID,
        *,
        page: int = 1,
        page_size: int = 50,
    ) -> PageResult[InventoryTransaction]:
        if await self._inventory.get_by_id(inventory_id) is None:
            raise NotFoundException("Inventory", inventory_id)
        return await self._transactions.list_for_inventory(
            inventory_id,
            page=page,
            page_size=page_size,
        )

    async def list_low_stock(self, *, limit: int = 100) -> list[Inventory]:
        return await self._inventory.list_low_stock(limit=limit)

    @staticmethod
    def available_quantity(inventory: Inventory) -> int:
        return max(inventory.quantity_on_hand - inventory.quantity_reserved, 0)

    @staticmethod
    def _validate_direction(
        transaction_type: InventoryTransactionType,
        quantity: int,
    ) -> None:
        if quantity == 0:
            raise ValidationException("Inventory adjustment cannot be zero")
        if transaction_type in _POSITIVE_TYPES and quantity < 0:
            raise ValidationException(
                f"{transaction_type.value} transactions require a positive quantity"
            )
        if transaction_type in _NEGATIVE_TYPES and quantity > 0:
            raise ValidationException(
                f"{transaction_type.value} transactions require a negative quantity"
            )
