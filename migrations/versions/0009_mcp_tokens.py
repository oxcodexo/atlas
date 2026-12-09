"""Per-scope MCP bearer tokens stored as hashes.

Revision ID: 0009_mcp_tokens
Revises: 0008_review_queue
Create Date: 2026-12-09
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from atlas.scopes import MCP_SCOPES

revision: str = "0009_mcp_tokens"
down_revision: str | None = "0008_review_queue"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    scope_list = ", ".join(f"'{scope}'" for scope in MCP_SCOPES)
    op.create_table(
        "mcp_tokens",
        sa.Column("scope", sa.String(length=16), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("rotated_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(f"scope IN ({scope_list})", name="ck_mcp_tokens_scope"),
        sa.PrimaryKeyConstraint("scope"),
    )
    op.create_index("ix_mcp_tokens_token_hash", "mcp_tokens", ["token_hash"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_mcp_tokens_token_hash", table_name="mcp_tokens")
    op.drop_table("mcp_tokens")
