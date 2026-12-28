"""Allow dynamically registered and metadata-document OAuth clients.

Revision ID: 0024_oauth_registration
Revises: 0023_oauth_refresh_tokens
Create Date: 2026-12-28
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0024_oauth_registration"
down_revision: str | None = "0023_oauth_refresh_tokens"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column("oauth_clients", "client_id", type_=sa.String(512))
    op.add_column(
        "oauth_clients",
        sa.Column("registration", sa.String(8), nullable=False, server_default="manual"),
    )


def downgrade() -> None:
    op.drop_column("oauth_clients", "registration")
    op.execute("DELETE FROM oauth_clients WHERE length(client_id) > 64")
    op.alter_column("oauth_clients", "client_id", type_=sa.String(64))
