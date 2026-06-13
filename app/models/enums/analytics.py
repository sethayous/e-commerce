from __future__ import annotations

from enum import StrEnum

# ═════════════════════════════════════════════════════════════════════════════
# ANALYTICS ENUMS
# ═════════════════════════════════════════════════════════════════════════════


class EventType(StrEnum):
    VIEW = "view"
    CLICK = "click"
    ADD_TO_CART = "add_to_cart"
    REMOVE_FROM_CART = "remove_from_cart"
    PURCHASE = "purchase"
    WISHLIST = "wishlist"
    SEARCH = "search"
    PAGE_VIEW = "page_view"
