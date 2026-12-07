"""Embedding cache and per-model vectors for hybrid retrieval.

Revision ID: 0007_embeddings_hybrid
Revises: 0006_wiki_foundation
Create Date: 2026-12-07
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector

revision: str = "0007_embeddings_hybrid"
down_revision: str | None = "0006_wiki_foundation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 0001 creates the extension. This is idempotent and makes the dependency
    # explicit for databases restored from a partial dump.
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    op.create_table(
        "embedding_cache",
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("model", sa.String(length=200), nullable=False),
        sa.Column("embedding", Vector(), nullable=False),
        sa.Column("dimension", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("content_hash", "model"),
    )
    op.create_index("ix_embedding_cache_model", "embedding_cache", ["model"])

    op.create_table(
        "chunk_embeddings",
        sa.Column("chunk_id", sa.Uuid(), nullable=False),
        sa.Column("model", sa.String(length=200), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("embedding", Vector(), nullable=False),
        sa.Column("dimension", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["chunk_id"], ["chunks.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("chunk_id", "model"),
    )
    op.create_index("ix_chunk_embeddings_model", "chunk_embeddings", ["model"])

    op.create_table(
        "wiki_page_embeddings",
        sa.Column("page_id", sa.String(length=200), nullable=False),
        sa.Column("model", sa.String(length=200), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("embedding", Vector(), nullable=False),
        sa.Column("dimension", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["page_id"], ["wiki_pages.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("page_id", "model"),
    )
    op.create_index("ix_wiki_page_embeddings_model", "wiki_page_embeddings", ["model"])


def downgrade() -> None:
    op.drop_index("ix_wiki_page_embeddings_model", table_name="wiki_page_embeddings")
    op.drop_table("wiki_page_embeddings")
    op.drop_index("ix_chunk_embeddings_model", table_name="chunk_embeddings")
    op.drop_table("chunk_embeddings")
    op.drop_index("ix_embedding_cache_model", table_name="embedding_cache")
    op.drop_table("embedding_cache")
