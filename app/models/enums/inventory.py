from enum import StrEnum


class InventoryTransactionType(StrEnum):
    INITIAL_STOCK = "initial_stock"
    PURCHASE = "purchase"
    RESTOCK = "restock"
    RETURN = "return"
    CANCELLED_ORDER = "cancelled_order"
    MANUAL_ADJUSTMENT = "manual_adjustment"
    DAMAGED = "damaged"
    LOST = "lost"
    TRANSFER = "transfer"
