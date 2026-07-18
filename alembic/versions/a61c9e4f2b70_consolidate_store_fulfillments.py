"""consolidate legacy store fulfillments

Revision ID: a61c9e4f2b70
Revises: f34b8d2c91a7
Create Date: 2026-07-18
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal

import sqlalchemy as sa
from alembic import op

revision: str = "a61c9e4f2b70"
down_revision: str | Sequence[str] | None = "f34b8d2c91a7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_STATUS_RANK = {
    "PENDING": 0,
    "CONFIRMED": 1,
    "PROCESSING": 2,
    "SHIPPED": 3,
    "DELIVERED": 4,
}


def _aggregate_status(statuses: list[str]) -> str:
    if statuses and all(status == "CANCELLED" for status in statuses):
        return "CANCELLED"
    if statuses and all(status == "REFUNDED" for status in statuses):
        return "REFUNDED"
    active = [status for status in statuses if status in _STATUS_RANK]
    return min(active, key=_STATUS_RANK.get) if active else statuses[0]


def _aggregate_payment_status(statuses: list[str]) -> str:
    if statuses and all(status == "SUCCEEDED" for status in statuses):
        return "SUCCEEDED"
    if statuses and all(status == "REFUNDED" for status in statuses):
        return "REFUNDED"
    if statuses and all(status == "PARTIALLY_REFUNDED" for status in statuses):
        return "PARTIALLY_REFUNDED"
    if statuses and all(status == "FAILED" for status in statuses):
        return "FAILED"
    if "PENDING" in statuses:
        return "PENDING"
    if "PROCESSING" in statuses:
        return "PROCESSING"
    return statuses[0] if statuses else "PENDING"


def upgrade() -> None:
    """Merge any pre-existing per-item rows into one row per order and store."""
    bind = op.get_bind()
    duplicate_groups = (
        bind.execute(
            sa.text(
                """
                SELECT order_id, vendor_id
                FROM order_fulfillments
                GROUP BY order_id, vendor_id
                HAVING COUNT(*) > 1
                """
            )
        )
        .mappings()
        .all()
    )
    order_items = sa.table(
        "order_items",
        sa.column("fulfillment_id", sa.UUID()),
        sa.column("vendor_id", sa.UUID()),
    )
    fulfillment_table = sa.table(
        "order_fulfillments",
        sa.column("id", sa.UUID()),
        sa.column("order_id", sa.UUID()),
        sa.column("vendor_id", sa.UUID()),
    )

    for group in duplicate_groups:
        rows = (
            bind.execute(
                sa.text(
                    """
                SELECT id, status::text AS status,
                       payment_status::text AS payment_status,
                       subtotal, shipping_amount, total_amount,
                       payment_submitted_at, payment_confirmed_at,
                       created_at, updated_at
                FROM order_fulfillments
                WHERE order_id = :order_id AND vendor_id = :vendor_id
                ORDER BY created_at, id
                """
                ),
                group,
            )
            .mappings()
            .all()
        )
        canonical = rows[0]
        fulfillment_ids = [row["id"] for row in rows]

        bind.execute(
            order_items.update()
            .where(order_items.c.fulfillment_id.in_(fulfillment_ids))
            .values(
                fulfillment_id=canonical["id"],
                vendor_id=group["vendor_id"],
            )
        )

        submitted = [
            row["payment_submitted_at"] for row in rows if row["payment_submitted_at"]
        ]
        confirmed = [
            row["payment_confirmed_at"] for row in rows if row["payment_confirmed_at"]
        ]
        bind.execute(
            sa.text(
                """
                UPDATE order_fulfillments
                SET status = CAST(:status AS orderstatus),
                    payment_status = CAST(:payment_status AS paymentstatus),
                    subtotal = :subtotal,
                    shipping_amount = :shipping_amount,
                    total_amount = :total_amount,
                    payment_submitted_at = :payment_submitted_at,
                    payment_confirmed_at = :payment_confirmed_at,
                    updated_at = :updated_at
                WHERE id = :canonical_id
                """
            ),
            {
                "canonical_id": canonical["id"],
                "status": _aggregate_status([row["status"] for row in rows]),
                "payment_status": _aggregate_payment_status(
                    [row["payment_status"] for row in rows]
                ),
                "subtotal": sum(
                    (Decimal(row["subtotal"]) for row in rows), Decimal("0.00")
                ),
                "shipping_amount": sum(
                    (Decimal(row["shipping_amount"]) for row in rows),
                    Decimal("0.00"),
                ),
                "total_amount": sum(
                    (Decimal(row["total_amount"]) for row in rows),
                    Decimal("0.00"),
                ),
                "payment_submitted_at": min(submitted) if submitted else None,
                "payment_confirmed_at": max(confirmed) if confirmed else None,
                "updated_at": max(row["updated_at"] for row in rows),
            },
        )

        bind.execute(
            fulfillment_table.delete().where(
                fulfillment_table.c.id.in_(fulfillment_ids[1:])
            )
        )

    # Some early development databases were created before this invariant was
    # present. Keep the operation idempotent for databases that already have it.
    bind.execute(
        sa.text(
            """
            DO $$
            BEGIN
                IF NOT EXISTS (
                    SELECT 1
                    FROM pg_constraint
                    WHERE conname = 'uq_order_fulfillment_vendor'
                      AND conrelid = 'order_fulfillments'::regclass
                ) THEN
                    ALTER TABLE order_fulfillments
                    ADD CONSTRAINT uq_order_fulfillment_vendor
                    UNIQUE (order_id, vendor_id);
                END IF;
            END
            $$;
            """
        )
    )


def downgrade() -> None:
    # Consolidating duplicate fulfillment data is intentionally irreversible.
    pass
