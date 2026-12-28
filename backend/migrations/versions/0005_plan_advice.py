"""plan advice: what a visitor told the chat about their needs, and the plans it suggested

One optional column; existing messages are not changed, and the previous app version keeps working.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-25 12:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Messages about suggestions mean nothing without this column, and the earlier app cannot read them.
OUTCOMES = "('ASK_NEEDS', 'SUGGESTED', 'NO_PLAN_FITS')"


def upgrade() -> None:
    op.add_column(
        "chat_messages",
        sa.Column(
            "advice",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.execute(f"DELETE FROM chat_messages WHERE outcome IN {OUTCOMES}")
    op.drop_column("chat_messages", "advice")
