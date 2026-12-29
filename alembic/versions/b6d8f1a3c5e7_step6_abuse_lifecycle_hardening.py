"""step 6 abuse and lifecycle hardening

Revision ID: b6d8f1a3c5e7
Revises: 5f8a2c4d7e91
Create Date: 2026-12-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b6d8f1a3c5e7"
down_revision: str | Sequence[str] | None = "5f8a2c4d7e91"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "token_version",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
    )

    op.add_column(
        "chatbot_conversations",
        sa.Column("guest_token_hash", sa.String(length=64), nullable=True),
    )
    # Rename duplicate session rows before enforcing unique ownership lookup.
    op.execute(
        sa.text(
            """
            UPDATE chatbot_conversations AS c
            SET session_id = substr(c.session_id, 1, 200) || '-dup-' || c.id::text
            WHERE c.id IN (
                SELECT ranked.id
                FROM (
                    SELECT id,
                           row_number() OVER (
                               PARTITION BY session_id
                               ORDER BY updated_at DESC, created_at DESC, id ASC
                           ) AS row_num
                    FROM chatbot_conversations
                ) AS ranked
                WHERE ranked.row_num > 1
            )
            """
        )
    )
    op.drop_index(
        "ix_chatbot_conversations_session_id",
        table_name="chatbot_conversations",
    )
    op.create_index(
        "ix_chatbot_conversations_session_id",
        "chatbot_conversations",
        ["session_id"],
        unique=True,
    )

    op.add_column(
        "behavior_events",
        sa.Column("dedupe_key", sa.String(length=128), nullable=True),
    )
    op.create_index(
        "ix_behavior_events_dedupe_key",
        "behavior_events",
        ["dedupe_key"],
        unique=True,
    )

    op.create_table(
        "review_helpful_votes",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("review_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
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
        sa.ForeignKeyConstraint(
            ["review_id"],
            ["reviews.id"],
            name=op.f("fk_review_helpful_votes_review_id_reviews"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_review_helpful_votes_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_review_helpful_votes")),
        sa.UniqueConstraint(
            "review_id",
            "user_id",
            name="uq_review_helpful_vote_review_user",
        ),
    )
    op.create_index(
        "ix_review_helpful_votes_user_id",
        "review_helpful_votes",
        ["user_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_review_helpful_votes_user_id",
        table_name="review_helpful_votes",
    )
    op.drop_table("review_helpful_votes")

    op.drop_index("ix_behavior_events_dedupe_key", table_name="behavior_events")
    op.drop_column("behavior_events", "dedupe_key")

    op.drop_index(
        "ix_chatbot_conversations_session_id",
        table_name="chatbot_conversations",
    )
    op.create_index(
        "ix_chatbot_conversations_session_id",
        "chatbot_conversations",
        ["session_id"],
        unique=False,
    )
    op.drop_column("chatbot_conversations", "guest_token_hash")

    op.drop_column("users", "token_version")
