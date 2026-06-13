# ═════════════════════════════════════════════════════════════════════════════
# USERS ENUMS
# ═════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

from enum import StrEnum


class UserRole(StrEnum):
    CUSTOMER = "customer"
    VENDOR = "vendor"
    ADMIN = "admin"
    SUPER_ADMIN = "super_admin"
