"""add vendor fulfillments and QR profile field

Revision ID: d71a9f25c8b4
Revises: c8f4a2d19b67
Create Date: 2026-07-17
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d71a9f25c8b4"
down_revision: str | Sequence[str] | None = "c8f4a2d19b67"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    order_status = postgresql.ENUM(
        "PENDING",
        "CONFIRMED",
        "PROCESSING",
        "SHIPPED",
        "DELIVERED",
        "CANCELLED",
        "REFUNDED",
        name="orderstatus",
        create_type=False,
    )
    payment_status = postgresql.ENUM(
        "PENDING",
        "PROCESSING",
        "SUCCEEDED",
        "FAILED",
        "REFUNDED",
        "PARTIALLY_REFUNDED",
        name="paymentstatus",
        create_type=False,
    )

    op.add_column("users", sa.Column("aba_qr_url", sa.String(length=500)))
    op.create_table(
        "order_fulfillments",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("order_id", sa.UUID(), nullable=False),
        sa.Column("vendor_id", sa.UUID(), nullable=False),
        sa.Column("status", order_status, nullable=False),
        sa.Column("payment_status", payment_status, nullable=False),
        sa.Column("subtotal", sa.Numeric(12, 2), nullable=False),
        sa.Column(
            "shipping_amount",
            sa.Numeric(12, 2),
            nullable=False,
            server_default="0.00",
        ),
        sa.Column("total_amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("payment_submitted_at", sa.DateTime(timezone=True)),
        sa.Column("payment_confirmed_at", sa.DateTime(timezone=True)),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["vendor_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "order_id", "vendor_id", name="uq_order_fulfillment_vendor"
        ),
    )
    op.create_index(
        "ix_order_fulfillments_vendor_status",
        "order_fulfillments",
        ["vendor_id", "status"],
    )
    op.create_index(
        "ix_order_fulfillments_order", "order_fulfillments", ["order_id"]
    )

    op.add_column("order_items", sa.Column("vendor_id", sa.UUID()))
    op.add_column("order_items", sa.Column("fulfillment_id", sa.UUID()))

    bind = op.get_bind()
    rows = bind.execute(
        sa.text(
            """
            SELECT
                oi.order_id,
                p.vendor_id,
                o.status,
                COALESCE(pay.status::text, 'PENDING') AS payment_status,
                SUM(oi.total_price) AS subtotal,
                o.created_at,
                o.updated_at
            FROM order_items oi
            JOIN products p ON p.id = oi.product_id
            JOIN orders o ON o.id = oi.order_id
            LEFT JOIN payments pay ON pay.order_id = o.id
            GROUP BY oi.order_id, p.vendor_id, o.status, pay.status,
                     o.created_at, o.updated_at
            """
        )
    ).mappings().all()

    fulfillment_table = sa.table(
        "order_fulfillments",
        sa.column("id", sa.UUID()),
        sa.column("order_id", sa.UUID()),
        sa.column("vendor_id", sa.UUID()),
        sa.column("status", order_status),
        sa.column("payment_status", payment_status),
        sa.column("subtotal", sa.Numeric(12, 2)),
        sa.column("shipping_amount", sa.Numeric(12, 2)),
        sa.column("total_amount", sa.Numeric(12, 2)),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("updated_at", sa.DateTime(timezone=True)),
    )

    for row in rows:
        fulfillment_id = uuid.uuid4()
        normalized_payment_status = (
            row["payment_status"]
            if row["payment_status"] in {"SUCCEEDED", "REFUNDED", "PARTIALLY_REFUNDED"}
            else "PENDING"
        )
        bind.execute(
            fulfillment_table.insert().values(
                id=fulfillment_id,
                order_id=row["order_id"],
                vendor_id=row["vendor_id"],
                status=row["status"],
                payment_status=normalized_payment_status,
                subtotal=row["subtotal"],
                shipping_amount=0,
                total_amount=row["subtotal"],
                created_at=row["created_at"],
                updated_at=row["updated_at"],
            )
        )
        bind.execute(
            sa.text(
                """
                UPDATE order_items oi
                SET vendor_id = :vendor_id, fulfillment_id = :fulfillment_id
                FROM products p
                WHERE oi.product_id = p.id
                  AND oi.order_id = :order_id
                  AND p.vendor_id = :vendor_id
                """
            ),
            {
                "vendor_id": row["vendor_id"],
                "fulfillment_id": fulfillment_id,
                "order_id": row["order_id"],
            },
        )

    op.alter_column("order_items", "vendor_id", nullable=False)
    op.alter_column("order_items", "fulfillment_id", nullable=False)
    op.create_foreign_key(
        "fk_order_items_vendor_id_users",
        "order_items",
        "users",
        ["vendor_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_order_items_fulfillment_id_order_fulfillments",
        "order_items",
        "order_fulfillments",
        ["fulfillment_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_index("ix_order_items_vendor_id", "order_items", ["vendor_id"])
    op.create_index(
        "ix_order_items_fulfillment_id", "order_items", ["fulfillment_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_order_items_fulfillment_id", table_name="order_items")
    op.drop_index("ix_order_items_vendor_id", table_name="order_items")
    op.drop_constraint(
        "fk_order_items_fulfillment_id_order_fulfillments",
        "order_items",
        type_="foreignkey",
    )
    op.drop_constraint(
        "fk_order_items_vendor_id_users", "order_items", type_="foreignkey"
    )
    op.drop_column("order_items", "fulfillment_id")
    op.drop_column("order_items", "vendor_id")
    op.drop_index("ix_order_fulfillments_order", table_name="order_fulfillments")
    op.drop_index(
        "ix_order_fulfillments_vendor_status", table_name="order_fulfillments"
    )
    op.drop_table("order_fulfillments")
    op.drop_column("users", "aba_qr_url")
