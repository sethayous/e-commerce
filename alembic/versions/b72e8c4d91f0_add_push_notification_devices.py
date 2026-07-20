"""add push notification devices

Revision ID: b72e8c4d91f0
Revises: a61c9e4f2b70
Create Date: 2026-07-19
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b72e8c4d91f0"
down_revision: str | Sequence[str] | None = "a61c9e4f2b70"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "push_notification_devices",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("token", sa.Text(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("platform", sa.String(length=20), nullable=False),
        sa.Column("device_id", sa.String(length=255), nullable=True),
        sa.Column("app_version", sa.String(length=50), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column(
            "last_seen_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_push_notification_devices_user_id",
        "push_notification_devices",
        ["user_id"],
    )
    op.create_index(
        "ix_push_notification_devices_user_active",
        "push_notification_devices",
        ["user_id", "is_active"],
    )
    op.create_index(
        "ux_push_notification_devices_token_hash",
        "push_notification_devices",
        ["token_hash"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index(
        "ux_push_notification_devices_token_hash",
        table_name="push_notification_devices",
    )
    op.drop_index(
        "ix_push_notification_devices_user_active",
        table_name="push_notification_devices",
    )
    op.drop_index(
        "ix_push_notification_devices_user_id",
        table_name="push_notification_devices",
    )
    op.drop_table("push_notification_devices")
