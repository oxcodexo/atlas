"""Rebuildable wiki index, links, and evidence.

Revision ID: 0006_wiki_foundation
Revises: 0005_chunks_search
Create Date: 2026-12-07
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006_wiki_foundation"
down_revision: str | None = "0005_chunks_search"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "wiki_pages",
        sa.Column("id", sa.String(length=200), nullable=False),
        sa.Column("course", sa.String(length=16), nullable=False),
        sa.Column("type", sa.String(length=16), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("origin", sa.String(length=16), nullable=False),
        sa.Column("ai_generated", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("path", sa.String(length=500), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column(
            "frontmatter",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "indexed_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "tsv_french",
            postgresql.TSVECTOR(),
            sa.Computed("to_tsvector('french', title || ' ' || body)", persisted=True),
            nullable=False,
        ),
        sa.Column(
            "tsv_english",
            postgresql.TSVECTOR(),
            sa.Computed("to_tsvector('english', title || ' ' || body)", persisted=True),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("path", name="uq_wiki_pages_path"),
    )
    op.create_index(
        "ix_wiki_pages_course_type_status",
        "wiki_pages",
        ["course", "type", "status"],
    )
    op.create_index(
        "ix_wiki_pages_tsv_french",
        "wiki_pages",
        ["tsv_french"],
        postgresql_using="gin",
    )
    op.create_index(
        "ix_wiki_pages_tsv_english",
        "wiki_pages",
        ["tsv_english"],
        postgresql_using="gin",
    )
    op.create_index("ix_wiki_pages_updated_at", "wiki_pages", ["updated_at"])

    op.create_table(
        "wiki_links",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("page_id", sa.String(length=200), nullable=False),
        sa.Column("target", sa.String(length=500), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("resolved", sa.Boolean(), nullable=False),
        sa.Column("target_page_id", sa.String(length=200), nullable=True),
        sa.ForeignKeyConstraint(["page_id"], ["wiki_pages.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("page_id", "target", "kind", name="uq_wiki_links_page_target"),
    )
    op.create_index("ix_wiki_links_page_id", "wiki_links", ["page_id"])
    op.create_index("ix_wiki_links_target_page_id", "wiki_links", ["target_page_id"])

    op.create_table(
        "wiki_evidence",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("page_id", sa.String(length=200), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("source_ref", sa.String(length=200), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=True),
        sa.Column("quote", sa.Text(), nullable=False),
        sa.Column(
            "bbox",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["page_id"], ["wiki_pages.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("page_id", "position", name="uq_wiki_evidence_page_position"),
    )
    op.create_index("ix_wiki_evidence_page_id", "wiki_evidence", ["page_id"])


def downgrade() -> None:
    op.drop_index("ix_wiki_evidence_page_id", table_name="wiki_evidence")
    op.drop_table("wiki_evidence")
    op.drop_index("ix_wiki_links_target_page_id", table_name="wiki_links")
    op.drop_index("ix_wiki_links_page_id", table_name="wiki_links")
    op.drop_table("wiki_links")
    op.drop_index("ix_wiki_pages_updated_at", table_name="wiki_pages")
    op.drop_index("ix_wiki_pages_tsv_english", table_name="wiki_pages")
    op.drop_index("ix_wiki_pages_tsv_french", table_name="wiki_pages")
    op.drop_index("ix_wiki_pages_course_type_status", table_name="wiki_pages")
    op.drop_table("wiki_pages")
