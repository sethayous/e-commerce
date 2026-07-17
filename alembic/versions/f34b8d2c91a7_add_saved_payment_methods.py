"""add saved payment methods

Revision ID: f34b8d2c91a7
Revises: e92c7a4b1d63
Create Date: 2026-07-18
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "f34b8d2c91a7"
down_revision: str | Sequence[str] | None = "e92c7a4b1d63"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("stripe_customer_id", sa.String(length=255), nullable=True),
    )
    op.create_index(
        op.f("ix_users_stripe_customer_id"),
        "users",
        ["stripe_customer_id"],
        unique=True,
    )

    op.create_table(
        "saved_payment_methods",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("provider", sa.String(length=20), nullable=False),
        sa.Column("provider_customer_id", sa.String(length=255), nullable=False),
        sa.Column("provider_payment_method_id", sa.String(length=255), nullable=False),
        sa.Column("label", sa.String(length=50), nullable=False),
        sa.Column("card_brand", sa.String(length=50), nullable=False),
        sa.Column("card_last4", sa.String(length=4), nullable=False),
        sa.Column("exp_month", sa.SmallInteger(), nullable=False),
        sa.Column("exp_year", sa.SmallInteger(), nullable=False),
        sa.Column("cardholder_name", sa.String(length=255), nullable=True),
        sa.Column(
            "billing_address",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column("is_default", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "exp_month >= 1 AND exp_month <= 12",
            name=op.f("ck_saved_payment_methods_exp_month_between_1_and_12"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_saved_payment_methods_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_saved_payment_methods")),
        sa.UniqueConstraint(
            "provider",
            "provider_payment_method_id",
            name="uq_saved_payment_methods_provider_reference",
        ),
    )
    op.create_index(
        op.f("ix_saved_payment_methods_provider_customer_id"),
        "saved_payment_methods",
        ["provider_customer_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_saved_payment_methods_user_id"),
        "saved_payment_methods",
        ["user_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_saved_payment_methods_user_id"),
        table_name="saved_payment_methods",
    )
    op.drop_index(
        op.f("ix_saved_payment_methods_provider_customer_id"),
        table_name="saved_payment_methods",
    )
    op.drop_table("saved_payment_methods")
    op.drop_index(op.f("ix_users_stripe_customer_id"), table_name="users")
    op.drop_column("users", "stripe_customer_id")
