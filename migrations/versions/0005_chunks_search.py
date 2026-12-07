"""Chunks with French and English full-text indexes.

Revision ID: 0005_chunks_search
Revises: 0004_language_stage_codes
Create Date: 2026-12-07
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from atlas.chunking import chunk_page
from atlas.conversion import ConvertedBlock, ConvertedPage

revision: str = "0005_chunks_search"
down_revision: str | None = "0004_language_stage_codes"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "chunks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("source_page_id", sa.Uuid(), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("token_count", sa.Integer(), nullable=False),
        sa.Column(
            "bbox",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "tsv_french",
            postgresql.TSVECTOR(),
            sa.Computed("to_tsvector('french', text)", persisted=True),
            nullable=False,
        ),
        sa.Column(
            "tsv_english",
            postgresql.TSVECTOR(),
            sa.Computed("to_tsvector('english', text)", persisted=True),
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
        sa.ForeignKeyConstraint(["source_id"], ["sources.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["source_page_id"], ["source_pages.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source_page_id", "chunk_index", name="uq_chunks_page_index"),
        sa.UniqueConstraint("source_page_id", "content_hash", name="uq_chunks_page_hash"),
    )
    op.create_index("ix_chunks_source_id", "chunks", ["source_id"])
    op.create_index("ix_chunks_source_page_id", "chunks", ["source_page_id"])
    op.create_index(
        "ix_chunks_tsv_french",
        "chunks",
        ["tsv_french"],
        postgresql_using="gin",
    )
    op.create_index(
        "ix_chunks_tsv_english",
        "chunks",
        ["tsv_english"],
        postgresql_using="gin",
    )
    _backfill_chunks()


def _backfill_chunks() -> None:
    """Index pages ingested before this migration so they are searchable too."""

    bind = op.get_bind()
    pages = (
        bind.execute(
            sa.text(
                "SELECT id, source_id, page_number, markdown, text, blocks "
                "FROM source_pages ORDER BY source_id, page_number"
            )
        )
        .mappings()
        .all()
    )
    for page_row in pages:
        page = ConvertedPage(
            page_number=page_row["page_number"],
            markdown=page_row["markdown"],
            text=page_row["text"],
            blocks=[
                ConvertedBlock(
                    kind=str(block.get("kind", "text")),
                    text=str(block.get("text", "")),
                    markdown=str(block.get("markdown", "")),
                    bbox=block.get("bbox"),
                )
                for block in (page_row["blocks"] or [])
                if isinstance(block, dict)
            ],
        )
        for chunk_index, chunk in enumerate(chunk_page(page)):
            bind.execute(
                sa.text(
                    "INSERT INTO chunks ("
                    "id, source_id, source_page_id, page_number, chunk_index, "
                    "text, content_hash, token_count, bbox"
                    ") VALUES ("
                    ":id, :source_id, :source_page_id, :page_number, :chunk_index, "
                    ":text, :content_hash, :token_count, CAST(:bbox AS jsonb)"
                    ")"
                ),
                {
                    "id": uuid.uuid4(),
                    "source_id": page_row["source_id"],
                    "source_page_id": page_row["id"],
                    "page_number": page_row["page_number"],
                    "chunk_index": chunk_index,
                    "text": chunk.text,
                    "content_hash": chunk.content_hash,
                    "token_count": chunk.token_count,
                    "bbox": json.dumps(chunk.bbox),
                },
            )


def downgrade() -> None:
    op.drop_index("ix_chunks_tsv_english", table_name="chunks")
    op.drop_index("ix_chunks_tsv_french", table_name="chunks")
    op.drop_index("ix_chunks_source_page_id", table_name="chunks")
    op.drop_index("ix_chunks_source_id", table_name="chunks")
    op.drop_table("chunks")
