"""Document-level source trash state for the source lifecycle.

Revision ID: 0019_source_trash_lifecycle
Revises: 0018_batch_duplicate_versions
Create Date: 2026-12-21
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0019_source_trash_lifecycle"
down_revision: str | None = "0018_batch_duplicate_versions"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Trash is a document-level state on every version row, separate from the
    # per-version ingest lifecycle status.
    op.add_column(
        "sources",
        sa.Column("trashed_at", sa.DateTime(timezone=True), nullable=True),
    )

    bind = op.get_bind()
    # Existing archived rows move into Trash together with every version of the
    # same document so a document chain never drifts apart.
    bind.execute(
        sa.text(
            """
            UPDATE sources AS source
            SET trashed_at = trashed.document_trashed_at
            FROM (
                SELECT document_id,
                       MAX(COALESCE(archived_at, created_at)) AS document_trashed_at
                FROM sources
                GROUP BY document_id
                HAVING bool_or(status = 'archived')
            ) AS trashed
            WHERE source.document_id = trashed.document_id
            """
        )
    )
    # Archived rows lost their previous lifecycle status. A version that has a
    # newer version in the same document recovers as superseded; the latest
    # archived version with extracted pages can safely return as ready, and
    # anything else requires a fresh ingestion pass when it is restored.
    bind.execute(
        sa.text(
            """
            UPDATE sources AS source
            SET status = CASE
                WHEN EXISTS (
                    SELECT 1
                    FROM sources AS newer
                    WHERE newer.document_id = source.document_id
                      AND newer.version > source.version
                ) THEN 'superseded'
                WHEN EXISTS (
                    SELECT 1 FROM source_pages AS page WHERE page.source_id = source.id
                ) THEN 'ready'
                ELSE 'queued'
            END
            WHERE source.status = 'archived'
            """
        )
    )
    # Cancelled ingestion for migrated trashed documents must not keep running.
    bind.execute(
        sa.text(
            """
            UPDATE jobs
            SET status = 'cancelled',
                stage = 'cancelled',
                finished_at = COALESCE(finished_at, now()),
                updated_at = now()
            WHERE status IN ('queued', 'running')
              AND kind = 'source.ingest'
              AND payload->>'source_id' IN (
                  SELECT id::text FROM sources WHERE trashed_at IS NOT NULL
              )
            """
        )
    )
    op.drop_column("sources", "archived_at")


def downgrade() -> None:
    op.add_column(
        "sources",
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
    )
    bind = op.get_bind()
    bind.execute(
        sa.text(
            """
            UPDATE sources
            SET archived_at = trashed_at,
                status = 'archived'
            WHERE trashed_at IS NOT NULL
            """
        )
    )
    op.drop_column("sources", "trashed_at")
