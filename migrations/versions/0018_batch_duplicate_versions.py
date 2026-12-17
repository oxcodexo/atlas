"""Per-file duplicate hash resolution for source batches.

Revision ID: 0018_batch_duplicate_versions
Revises: 0017_source_batches
Create Date: 2026-12-17
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0018_batch_duplicate_versions"
down_revision: str | None = "0017_source_batches"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # A batch may explicitly add identical bytes as a new version of the same
    # document. Single-file uploads keep checking the hash in the API layer.
    op.drop_constraint("uq_sources_sha256", "sources", type_="unique")
    op.create_index("ix_sources_sha256", "sources", ["sha256"])

    op.add_column(
        "source_batch_items",
        sa.Column("storage_path", sa.String(length=500), nullable=True),
    )
    op.add_column(
        "source_batch_items",
        sa.Column("duplicate_source_id", sa.Uuid(), nullable=True),
    )
    op.add_column(
        "source_batch_items",
        sa.Column("duplicate_decision", sa.String(length=16), nullable=True),
    )
    op.add_column(
        "source_batch_items",
        sa.Column("duplicate_decided_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_source_batch_items_duplicate_source_id",
        "source_batch_items",
        "sources",
        ["duplicate_source_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_source_batch_items_duplicate_source_id",
        "source_batch_items",
        ["duplicate_source_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_source_batch_items_duplicate_source_id",
        table_name="source_batch_items",
    )
    op.drop_constraint(
        "fk_source_batch_items_duplicate_source_id",
        "source_batch_items",
        type_="foreignkey",
    )
    op.drop_column("source_batch_items", "duplicate_decided_at")
    op.drop_column("source_batch_items", "duplicate_decision")
    op.drop_column("source_batch_items", "duplicate_source_id")
    op.drop_column("source_batch_items", "storage_path")

    op.drop_index("ix_sources_sha256", table_name="sources")
    op.create_unique_constraint("uq_sources_sha256", "sources", ["sha256"])
