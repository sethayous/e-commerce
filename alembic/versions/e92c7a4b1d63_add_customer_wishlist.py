"""add customer wishlist

Revision ID: e92c7a4b1d63
Revises: d71a9f25c8b4
Create Date: 2026-07-17
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e92c7a4b1d63"
down_revision: str | Sequence[str] | None = "d71a9f25c8b4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "wishlist_items",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("product_id", sa.UUID(), nullable=False),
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
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["products.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_id",
            "product_id",
            name="uq_wishlist_items_user_product",
        ),
    )
    op.create_index(
        "ix_wishlist_items_user_created_at",
        "wishlist_items",
        ["user_id", "created_at"],
    )
    op.create_index(
        "ix_wishlist_items_product_id",
        "wishlist_items",
        ["product_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_wishlist_items_product_id",
        table_name="wishlist_items",
    )
    op.drop_index(
        "ix_wishlist_items_user_created_at",
        table_name="wishlist_items",
    )
    op.drop_table("wishlist_items")
