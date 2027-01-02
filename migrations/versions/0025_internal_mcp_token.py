"""Single owner/internal MCP token covering every path scope.

Revision ID: 0025_internal_mcp_token
Revises: 0024_oauth_registration
Create Date: 2027-01-02
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from atlas.scopes import MCP_OWNER_SCOPE, MCP_SCOPES

revision: str = "0025_internal_mcp_token"
down_revision: str | None = "0024_oauth_registration"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "mcp_tokens",
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.drop_constraint("ck_mcp_tokens_scope", "mcp_tokens", type_="check")
    scope_list = ", ".join(f"'{scope}'" for scope in (*MCP_SCOPES, MCP_OWNER_SCOPE))
    op.create_check_constraint(
        "ck_mcp_tokens_scope",
        "mcp_tokens",
        f"scope IN ({scope_list})",
    )


def downgrade() -> None:
    # Legacy active rows survive a downgrade; the owner token and any revoked
    # legacy row are removed so a revoked credential cannot be resurrected by
    # the older schema, which has no revoked_at column.
    op.execute(
        f"DELETE FROM mcp_tokens WHERE scope = '{MCP_OWNER_SCOPE}' OR revoked_at IS NOT NULL"
    )
    op.drop_constraint("ck_mcp_tokens_scope", "mcp_tokens", type_="check")
    scope_list = ", ".join(f"'{scope}'" for scope in MCP_SCOPES)
    op.create_check_constraint(
        "ck_mcp_tokens_scope",
        "mcp_tokens",
        f"scope IN ({scope_list})",
    )
    op.drop_column("mcp_tokens", "revoked_at")
