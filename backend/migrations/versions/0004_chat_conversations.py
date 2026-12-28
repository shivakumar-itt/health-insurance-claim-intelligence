"""chat conversations: questions asked outside a case, and plan sources of answers

Existing messages keep their case and are not changed. The previous app version keeps working: the
new columns are optional or have a default.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-25 10:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PLAN_COLUMNS = ("plan_ids", "plan_sources")


def upgrade() -> None:
    op.create_table(
        "chat_conversations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_chat_conversations")),
    )
    op.create_index(
        op.f("ix_chat_conversations_last_used_at"), "chat_conversations", ["last_used_at"]
    )
    op.alter_column("chat_messages", "case_id", existing_type=sa.Uuid(), nullable=True)
    op.add_column("chat_messages", sa.Column("conversation_id", sa.Uuid(), nullable=True))
    for name in PLAN_COLUMNS:
        op.add_column(
            "chat_messages",
            sa.Column(
                name,
                sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
                server_default="[]",
                nullable=False,
            ),
        )
    op.create_index(op.f("ix_chat_messages_conversation_id"), "chat_messages", ["conversation_id"])
    op.create_foreign_key(
        op.f("fk_chat_messages_conversation_id_chat_conversations"),
        "chat_messages",
        "chat_conversations",
        ["conversation_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_check_constraint(
        op.f("ck_chat_messages_one_owner"),
        "chat_messages",
        "num_nonnulls(case_id, conversation_id) = 1",
    )


def downgrade() -> None:
    """Conversations outside a case are lost: the earlier table cannot hold them."""
    op.execute("DELETE FROM chat_messages WHERE case_id IS NULL")
    op.drop_constraint(op.f("ck_chat_messages_one_owner"), "chat_messages", type_="check")
    op.drop_constraint(
        op.f("fk_chat_messages_conversation_id_chat_conversations"),
        "chat_messages",
        type_="foreignkey",
    )
    op.drop_index(op.f("ix_chat_messages_conversation_id"), table_name="chat_messages")
    for name in ("conversation_id", *PLAN_COLUMNS):
        op.drop_column("chat_messages", name)
    op.alter_column("chat_messages", "case_id", existing_type=sa.Uuid(), nullable=False)
    op.drop_table("chat_conversations")
